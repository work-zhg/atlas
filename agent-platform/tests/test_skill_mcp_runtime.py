"""运行时对技能 / MCP 的消费（doc/skill-mcp-backend-design.html §7–§11）。

★ 不用 clean_db：开发库与测试共用，clean_db 会清掉开发者的 agent。这里需要
  写库的用例都在一个**最后回滚**的事务里做。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from atlas_agent.config import Settings
from atlas_agent.errors import InvalidReference
from atlas_agent.providers.filesystem.skill_copy import SkillResolver, SkillUnavailable
from atlas_agent.providers.mcp import (
    AgentAccess,
    CallContext,
    KeyAuth,
    McpServerConfig,
    McpUnavailable,
    NativeMcpTools,
    SegmentSessions,
)
from atlas_agent.providers.mcp.catalog import McpToolDef, ServerSnapshot
from atlas_agent.providers.mcp.cli import cli_mcp_servers
from atlas_agent.schemas.agent import AgentSpecIn, SkillRefIn, SubAgentSpecIn
from atlas_agent.services.spec_refs import ReferenceGuard
from atlas_agent.skills import (
    FakeSkillDirectory,
    HttpSkillDirectory,
    SkillServiceUnavailable,
    UnconfiguredSkillDirectory,
    override_skill_directory,
)
from atlas_agent.skills.client import SkillClient
from atlas_agent.skills.directory import SkillNotFound
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, ModelSpec, SkillRefSpec
from atlas_engine.runtime.skill_events import SkillLoadTracker, skill_slug_of
from atlas_skill.schemas import SkillCatalogItem, SkillVersionBrief, SkillVersionOut
from atlas_tenancy import TenantScope

from tests.fake_uc import AS_USER, TEST_TENANT


async def _pin(spec: Any, *, settings: Any, redis: Any, previous: Any = None) -> Any:
    return await ReferenceGuard(settings, redis).pin(spec, previous=previous)


def _settings(**kw: Any) -> Settings:
    return Settings(**kw)  # type: ignore[call-arg]


@pytest.fixture
def fake_skills() -> Iterator[FakeSkillDirectory]:
    fake = FakeSkillDirectory()
    override_skill_directory(fake)
    yield fake
    override_skill_directory(None)


# ═══════════════════════════════════════════════ skill.loaded 的识别


def _started(call_id: str, path: str, name: str = "read_file") -> dict[str, Any]:
    return {"call_id": call_id, "name": name, "args": {"file_path": path}}


def test_skill_loaded_on_completed_read_only_once() -> None:
    tracker = SkillLoadTracker([SkillRefSpec(slug="demo", version=3)])
    assert tracker.observe(EventType.TOOL_STARTED, _started("c1", "/skills/demo/SKILL.md")) == []
    out = tracker.observe(EventType.TOOL_COMPLETED, {"call_id": "c1"})
    assert out == [(EventType.SKILL_LOADED, {"slug": "demo", "version": 3, "call_id": "c1"})]
    # 同一技能再读一次（分段读长文件很常见）不重复报
    tracker.observe(EventType.TOOL_STARTED, _started("c2", "/skills/demo/SKILL.md"))
    assert tracker.observe(EventType.TOOL_COMPLETED, {"call_id": "c2"}) == []


def test_failed_read_and_unknown_skill_are_not_loads() -> None:
    tracker = SkillLoadTracker([SkillRefSpec(slug="demo", version=1)])
    tracker.observe(EventType.TOOL_STARTED, _started("c1", "/skills/demo/SKILL.md"))
    assert tracker.observe(EventType.TOOL_FAILED, {"call_id": "c1"}) == []
    tracker.observe(EventType.TOOL_STARTED, _started("c2", "/skills/other/SKILL.md"))
    assert tracker.observe(EventType.TOOL_COMPLETED, {"call_id": "c2"}) == []


@pytest.mark.parametrize(
    ("args", "slug"),
    [
        ({"file_path": "/data/skills/demo/3/SKILL.md"}, "demo"),  # 一个人共用的技能目录
        ({"file_path": "/skills/demo/SKILL.md"}, "demo"),  # 旧布局
        ({"path": "skills/demo/SKILL.md"}, "demo"),
        ({"file_path": "/skills/demo/references/a.md"}, None),  # 读参考文档不算「选中」
        ({"file_path": "/workspace/skills/demo/SKILL.md"}, None),
        ("not-a-dict", None),
    ],
)
def test_skill_slug_of(args: Any, slug: str | None) -> None:
    assert skill_slug_of(args) == slug


async def test_runner_emits_notices_right_after_run_started() -> None:
    from atlas_agent.executor.segment_data import Segment
    from atlas_engine.runtime.runner import TurnDriver

    from tests.fakes import text_model
    from tests.graphs import build_graph

    spec = AgentSpec(slug="a", name="A", system_prompt="p", model=ModelSpec(model="claude-opus-5"))
    notice = (EventType.SKILL_SKIPPED, {"slug": "x", "version": 1, "reason": "revoked"})
    events = [
        e
        async for e in TurnDriver(uuid.uuid4()).run(
            build_graph(spec, text_model("hi")),
            Segment(spec=spec, input_content="q", thread=None),  # type: ignore[arg-type]
            notices=[notice],
        )
    ]
    assert [e.type for e in events[:2]] == [EventType.RUN_STARTED, EventType.SKILL_SKIPPED]
    assert [e.seq for e in events] == list(range(1, len(events) + 1))  # 契约规则 2


# ═══════════════════════════════════════════════ HttpSkillDirectory 的两层缓存

OTHER_TENANT = "00000000-0000-0000-0000-00000000000b"


def _version(slug: str = "demo", version: int = 1, **kw: Any) -> SkillVersionOut:
    return SkillVersionOut(
        slug=slug,
        version=version,
        status=kw.pop("status", "published"),
        description=kw.pop("description", f"{slug} 的描述"),
        content_hash=f"sha256:{slug}{version}",
        size_bytes=10,
        file_count=1,
        has_scripts=False,
        **kw,
    )


class NoSnapshots:
    """不存上一次的结果：那部分在 test_skill_snapshots.py。"""

    async def load(self, tenant: str) -> None:
        return None

    async def save(self, tenant: str, snapshot: Any) -> None:
        return None


class _Server:
    """技能应用的替身：可以随时「宕机」，并记下被请求了什么。"""

    def __init__(self) -> None:
        self.versions = {("demo", 1): _version()}
        #: 别的租户的同名技能（X-Tenant-Id 不是测试租户时给这些）
        self.elsewhere: dict[tuple[str, int], SkillVersionOut] = {}
        self.catalog_status = "published"
        self.down = False
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.down:
            raise httpx.ConnectError("down", request=request)
        versions = self.versions
        if request.headers.get("x-tenant-id") != TEST_TENANT:
            versions = self.elsewhere
        if request.url.path == "/internal/skills/catalog":
            item = SkillCatalogItem(
                slug="demo",
                source="builtin",
                latest=1 if self.catalog_status == "published" else None,
                versions=[SkillVersionBrief(version=1, status=self.catalog_status)],  # type: ignore[arg-type]
            )
            return httpx.Response(200, json=[item.model_dump(mode="json")])
        assert request.url.path == "/internal/skills/versions/batch"
        refs = [(r["slug"], r["version"]) for r in json.loads(request.content)["refs"]]
        found = [versions[ref].model_dump(mode="json") for ref in refs if ref in versions]
        return httpx.Response(200, json=found)

    def directory(self, cache_dir: Path | None, ttl: float = 60) -> HttpSkillDirectory:
        client = SkillClient("http://skill", transport=httpx.MockTransport(self.handler))
        return HttpSkillDirectory(
            client, cache_dir=cache_dir, status_ttl_s=ttl, snapshots=NoSnapshots()
        )


async def test_version_content_is_cached_forever_on_disk(tmp_path: Path) -> None:
    server = _Server()
    first = server.directory(tmp_path)
    assert (await first.get("demo", 1)).description == "demo 的描述"
    content_calls = [c for c in server.calls if "/versions/" in c]
    assert len(content_calls) == 1
    await first.get("demo", 1)
    assert [c for c in server.calls if "/versions/" in c] == content_calls  # 内存命中

    # 进程重启 + 技能应用宕机：磁盘缓存照样装配
    server.down = True
    restarted = server.directory(tmp_path)
    assert (await restarted.get("demo", 1)).slug == "demo"


async def test_status_comes_from_catalog_not_from_cached_content(tmp_path: Path) -> None:
    server = _Server()
    directory = server.directory(tmp_path, ttl=0)
    await directory.get("demo", 1)
    server.catalog_status = "revoked"
    assert (await directory.get("demo", 1)).status == "revoked"
    assert await directory.revoked() == frozenset({("demo", 1)})


async def test_stale_catalog_is_used_when_skill_app_goes_down(tmp_path: Path) -> None:
    server = _Server()
    directory = server.directory(tmp_path, ttl=0)
    assert (await directory.latest("demo")) is not None
    server.down = True
    # TTL 已过但拉不到：用上一次的，而不是让运行时停摆
    assert [c.slug for c in await directory.catalog()] == ["demo"]


async def test_caches_are_per_tenant(tmp_path: Path) -> None:
    """两个租户的 demo@v1 是两份内容：内存、磁盘缓存都不能串。"""
    server = _Server()
    server.elsewhere = {("demo", 1): _version(description="别的租户的 demo")}
    directory = server.directory(tmp_path)
    assert (await directory.get("demo", 1)).description == "demo 的描述"
    with TenantScope.enter(uuid.UUID(OTHER_TENANT)):
        assert (await directory.get("demo", 1)).description == "别的租户的 demo"
        restarted = server.directory(tmp_path)
        server.down = True  # 进程重启 + 技能应用宕机：磁盘缓存也按租户
        assert (await restarted.get("demo", 1)).description == "别的租户的 demo"
    assert (await restarted.get("demo", 1)).description == "demo 的描述"


async def test_resolve_skills_always_carries_the_storage_key() -> None:
    """不要描述（建会话、子智能体、CLI）也要查版本：拷贝要按它的 storage_key。"""
    fake = FakeSkillDirectory()
    fake.add("demo", 1, storage_key=f"{TEST_TENANT}/_skills/demo/1/")
    [meta], _ = await SkillResolver(fake).resolve(
        [SkillRefSpec("demo", 1)], with_descriptions=False
    )
    assert (meta.description, meta.storage_key) == ("demo", f"{TEST_TENANT}/_skills/demo/1/")


async def test_many_skills_cost_one_request(tmp_path: Path) -> None:
    """装 1 个和装 30 个技能，都只向技能应用要一次内容；缓存过的不再要，没有的不在结果里。"""
    server = _Server()
    server.versions |= {(f"s{i}", 1): _version(f"s{i}") for i in range(30)}
    directory = server.directory(tmp_path)
    await directory.get("demo", 1)
    server.calls.clear()

    keys = [("demo", 1), *((f"s{i}", 1) for i in range(30)), ("nope", 1)]
    found = await directory.get_many(keys)
    assert found.keys() == set(keys) - {("nope", 1)}
    assert [c for c in server.calls if "/versions/" in c] == ["/internal/skills/versions/batch"]

    server.calls.clear()
    metas, _ = await SkillResolver(directory).resolve([SkillRefSpec(s, v) for s, v in keys[:-1]])
    assert [m.slug for m in metas] == [s for s, _ in keys[:-1]]
    assert [c for c in server.calls if "/versions/" in c] == []


async def test_first_fetch_failure_and_not_found() -> None:
    server = _Server()
    directory = server.directory(None)
    with pytest.raises(SkillNotFound):
        await directory.get("demo", 9)
    server.down = True
    with pytest.raises(SkillServiceUnavailable):
        await server.directory(None).get("demo", 1)


# ═══════════════════════════════════════════════ 契约：对着真实的 atlas-skill


@pytest.fixture
async def real_skill_app(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    """真实的技能应用 app（测试库 + moto 桶）—— 两边对 schemas 的理解必须一致。"""
    import os

    import boto3
    from atlas_skill import __main__ as skill_main
    from atlas_skill.access.usercenter import UserCenterGateway
    from atlas_skill.api.app import create_app
    from atlas_skill.db.session import get_engine as skill_engine
    from atlas_skill.db.session import get_sessionmaker as skill_sessions
    from atlas_skill.settings import get_settings as skill_settings
    from atlas_skill.store.objects import S3SkillStorage
    from moto import mock_aws
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    # 技能应用没有免鉴权模式：授权快照接替身（能上传、审核技能即可；人在请求头写的租户里）
    def snapshot(req: httpx.Request) -> httpx.Response:
        user = {"status": "active", "tenant_id": req.headers.get("x-tenant-id")}
        ops = ["skill:upload", "skill:review"]
        return httpx.Response(200, json={"can_access": True, "permissions": ops, "user": user})

    uc = UserCenterGateway("http://uc.invalid", transport=httpx.MockTransport(snapshot))
    test_db = "atlas_skill_test"
    saved = os.environ.get("ATLAS_SKILL_DATABASE_URL")
    os.environ["ATLAS_SKILL_DATABASE_URL"] = (
        f"postgresql+asyncpg://atlas:atlas@localhost:5433/{test_db}"
    )
    skill_settings.cache_clear()
    admin = create_async_engine(
        "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres", isolation_level="AUTOCOMMIT"
    )
    async with admin.connect() as conn:
        if not await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": test_db}
        ):
            await conn.execute(text(f"CREATE DATABASE {test_db}"))
    await admin.dispose()
    import asyncio

    await asyncio.to_thread(skill_main.migrate)
    async with skill_sessions()() as session:
        await session.execute(text("TRUNCATE skill, skill_version, skill_audit"))
        await session.commit()
    try:
        with mock_aws():
            client = boto3.client("s3", region_name="us-east-1")
            client.create_bucket(Bucket="contract-bucket")
            storage = S3SkillStorage(client, "contract-bucket")
            yield create_app(storage=storage, uc=uc), storage
    finally:
        await skill_engine().dispose()
        skill_engine.cache_clear()
        skill_sessions.cache_clear()
        if saved is None:
            os.environ.pop("ATLAS_SKILL_DATABASE_URL", None)
        else:
            os.environ["ATLAS_SKILL_DATABASE_URL"] = saved
        skill_settings.cache_clear()


async def test_contract_against_real_skill_app(real_skill_app: Any) -> None:
    app, _storage = real_skill_app
    transport = httpx.ASGITransport(app=app)
    headers = {**AS_USER, "X-Tenant-Id": TEST_TENANT}
    async with httpx.AsyncClient(transport=transport, base_url="http://sk", headers=headers) as c:
        import io
        import zipfile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("SKILL.md", "---\nname: demo\ndescription: 契约测试用的技能\n---\nbody")
        resp = await c.post(
            "/api/v1/skills",
            files={"file": ("s.zip", buf.getvalue(), "application/zip")},
            data={"source": "tenant"},
        )
        assert resp.status_code == 201, resp.text
        # 租户的技能一律经另一个人审核
        approve = f"/api/v1/skill-uploads/{resp.json()['id']}/approve"
        ok = await c.post(approve, json={"note": "ok"}, headers={"X-Uid": str(uuid.uuid4())})
        assert ok.status_code == 200, ok.text

    directory = HttpSkillDirectory(
        SkillClient("http://skill", transport=transport),
        cache_dir=None,
        status_ttl_s=60,
        snapshots=NoSnapshots(),
    )
    latest = await directory.latest("demo")
    assert latest is not None
    assert (latest.version, latest.description) == (1, "契约测试用的技能")
    assert latest.files[0].path == "SKILL.md"
    assert await directory.get_many([("demo", 1), ("demo", 9), ("nope", 1)]) == {
        ("demo", 1): latest
    }
    # 源仓库在租户目录下：运行时按它拷（SkillMeta.storage_key）
    assert latest.storage_key == f"{TEST_TENANT}/_skills/demo/1/"


# ═══════════════════════════════════════════════ 保存时钉死技能版本（G1）


def _spec(**kw: Any) -> AgentSpecIn:
    return AgentSpecIn(model={"model": "claude-sonnet-5"}, **kw)  # type: ignore[arg-type]


async def test_unpinned_version_resolves_to_latest(fake_skills: FakeSkillDirectory) -> None:
    fake_skills.add("demo", 1)
    fake_skills.add("demo", 2)
    out = await _pin(_spec(skills=[{"slug": "demo"}]), settings=_settings(), redis=None)
    assert [(s.slug, s.version) for s in out.skills] == [("demo", 2)]


async def test_revoked_and_disabled_rules(fake_skills: FakeSkillDirectory) -> None:
    fake_skills.add("bad", 1, status="revoked", status_reason="外传数据")
    fake_skills.add("old", 1, status="disabled")
    with pytest.raises(InvalidReference, match="紧急下架"):
        await _pin(_spec(skills=[{"slug": "bad", "version": 1}]), settings=_settings(), redis=None)
    with pytest.raises(InvalidReference, match="已停用"):
        await _pin(_spec(skills=[{"slug": "old", "version": 1}]), settings=_settings(), redis=None)
    # 上一版本已经引用着：沿用放行，否则这个 agent 再也改不了别的配置
    previous = _spec(skills=[{"slug": "old", "version": 1}])
    out = await _pin(
        _spec(skills=[{"slug": "old", "version": 1}]),
        settings=_settings(),
        redis=None,
        previous=previous,
    )
    assert out.skills[0].version == 1


async def test_missing_skill_and_budget(fake_skills: FakeSkillDirectory) -> None:
    fake_skills.add("long", 1, description="长" * 300)
    with pytest.raises(InvalidReference):
        await _pin(_spec(skills=[{"slug": "nope", "version": 1}]), settings=_settings(), redis=None)
    with pytest.raises(InvalidReference, match="超过上限"):
        await _pin(
            _spec(skills=[{"slug": "long", "version": 1}]),
            settings=_settings(skill_index_budget_chars=100),
            redis=None,
        )


async def test_subagent_skills_are_pinned_too(fake_skills: FakeSkillDirectory) -> None:
    fake_skills.add("demo", 4)
    sub = SubAgentSpecIn(
        name="helper", model={"model": "claude-sonnet-5"}, skills=[SkillRefIn(slug="demo")]
    )  # type: ignore[arg-type]
    out = await _pin(_spec(subagents=[sub]), settings=_settings(), redis=None)
    assert out.subagents[0].skills[0].version == 4


async def test_saving_reads_the_directory_once(fake_skills: FakeSkillDirectory) -> None:
    """主智能体和全部 SubAgent 的技能合在一起取：写了版本的一次、没写的一次，不随个数增长。"""
    for i in range(12):
        fake_skills.add(f"s{i}", 1)
    pinned = [SkillRefIn(slug=f"s{i}", version=1) for i in range(6)]
    unpinned = [SkillRefIn(slug=f"s{i}") for i in range(6, 12)]
    subs = [
        SubAgentSpecIn(name=f"h{i}", model={"model": "claude-sonnet-5"}, skills=unpinned)  # type: ignore[arg-type]
        for i in range(4)
    ]
    out = await _pin(_spec(skills=pinned, subagents=subs), settings=_settings(), redis=None)
    assert fake_skills.reads == 2
    assert [s.version for sub in out.subagents for s in sub.skills] == [1] * 24


async def test_without_skill_app_versions_must_be_explicit() -> None:
    override_skill_directory(None)
    settings = _settings(skill_base_url="")
    with pytest.raises(InvalidReference, match="版本号"):
        await _pin(_spec(skills=[{"slug": "demo"}]), settings=settings, redis=None)
    out = await _pin(_spec(skills=[{"slug": "demo", "version": 3}]), settings=settings, redis=None)
    assert out.skills[0].version == 3


def test_unpinned_ref_never_becomes_v0() -> None:
    """此前 version=None 悄悄变成 0，建会话时才因找不到 v0 失败。"""
    from atlas_engine.contracts import InvalidSpec

    with pytest.raises(InvalidSpec):
        SkillRefIn(slug="demo").to_engine()


# ═══════════════════════════════════════════════ 投送：下架过滤与描述


async def test_resolve_skills_skips_revoked_and_uses_directory_description() -> None:
    fake = FakeSkillDirectory()
    fake.add("ok", 1, description="审查过的描述")
    fake.add("bad", 1, status="revoked")
    metas, skipped = await SkillResolver(fake).resolve(
        [SkillRefSpec("ok", 1), SkillRefSpec("bad", 1)]
    )
    assert [(m.slug, m.description) for m in metas] == [("ok", "审查过的描述")]
    assert skipped == [{"slug": "bad", "version": 1, "reason": "revoked"}]


async def test_resolve_skills_without_skill_app_falls_back_to_slug() -> None:
    metas, skipped = await SkillResolver(UnconfiguredSkillDirectory()).resolve(
        [SkillRefSpec("demo", 2)]
    )
    assert [(m.slug, m.version, m.description) for m in metas] == [("demo", 2, "demo")]
    assert skipped == []


async def test_resolve_skills_unknown_version_fails_the_run() -> None:
    with pytest.raises(SkillUnavailable):
        await SkillResolver(FakeSkillDirectory()).resolve([SkillRefSpec("ghost", 1)])


# ═══════════════════════════════════════════════ MCP：复核闸门与定义漂移


def _tool(server: str, name: str, description: str = "d") -> McpToolDef:
    """一个工具定义（MCP 网关的元数据）。指纹随描述变：测漂移要的就是这一点。"""
    import hashlib

    return McpToolDef(
        server=server,
        name=name,
        description=description,
        input_schema={"type": "object"},
        digest=hashlib.sha256(f"{name}|{description}".encode()).hexdigest(),
    )


class _FakeCatalog:
    """McpCatalog 的内存替身（生产是 GatewayCatalog：读 MCP 网关的元数据）。"""

    def __init__(self, config: McpServerConfig, tools: list[McpToolDef]) -> None:
        self.config = config
        self.snap = ServerSnapshot(
            server=config.name, tools=tuple(tools), content_hash="h", fetched_at=0.0
        )

    def servers(self) -> list[McpServerConfig]:
        return [self.config]

    def server(self, name: str) -> McpServerConfig | None:
        return self.config if name == self.config.name else None

    def snapshot(self, name: str) -> ServerSnapshot:
        if name != self.config.name:
            raise McpUnavailable(name)
        return self.snap


CTX = CallContext(run_id=uuid.uuid4(), thread_id=uuid.uuid4(), user_id=uuid.uuid4())
#: 权限主体能用 srv、有 Key（闸门一另有测试：test_mcp_gateway.py）
ACCESS = AgentAccess(
    subject=str(CTX.user_id), servers={"srv": frozenset({"search"})}, key="mk-test"
)


def _sessions() -> SegmentSessions:
    return SegmentSessions(auth=KeyAuth("mk-test"))


def _cfg(**kw: Any) -> McpServerConfig:
    return McpServerConfig(name="srv", url="http://gateway/mcp/srv", **kw)


async def _tools_for(catalog: _FakeCatalog, names: list[str], **kw: Any) -> list[Any]:
    return await NativeMcpTools(catalog).tools_for(
        names, CTX, access=ACCESS, sessions=_sessions(), **kw
    )


async def test_unreviewed_definition_is_skipped_and_reported() -> None:
    catalog = _FakeCatalog(_cfg(review_required=True), [_tool("srv", "search")])
    notices: list[Any] = []
    tools = await _tools_for(catalog, ["mcp:srv:search"], notices=notices)
    assert tools == []
    assert notices[0][1]["action"] == "pending_review"

    digest = catalog.snap.tools[0].digest
    approved = {"srv": {("search", digest): "approved"}}
    tools = await _tools_for(catalog, ["mcp:srv:search"], reviews=approved)
    assert [t.name for t in tools] == ["srv__search"]

    rejected = {"srv": {("search", digest): "rejected"}}
    notices = []
    assert await _tools_for(catalog, ["mcp:srv:search"], reviews=rejected, notices=notices) == []
    assert notices[0][1]["action"] == "rejected"


@pytest.mark.parametrize(
    ("policy", "kept", "action"), [("warn", 1, "used"), ("block", 0, "blocked")]
)
async def test_drift_against_saved_digest(policy: str, kept: int, action: str) -> None:
    catalog = _FakeCatalog(_cfg(), [_tool("srv", "search", "现在的描述")])
    notices: list[Any] = []
    tools = await _tools_for(
        catalog,
        ["mcp:srv:search"],
        digests={"mcp:srv:search": "保存时的旧指纹"},
        drift_policy=policy,
        notices=notices,
    )
    assert len(tools) == kept
    assert {"action": action, "old_digest": "保存时的旧指纹"}.items() <= notices[0][1].items()


async def test_no_recorded_digest_means_no_drift_check() -> None:
    catalog = _FakeCatalog(_cfg(), [_tool("srv", "search")])
    notices: list[Any] = []
    tools = await _tools_for(catalog, ["mcp:srv:search"], notices=notices)
    assert len(tools) == 1 and notices == []


# ═══════════════════════════════════════════════ ACP 下发（MCP 方案设计 §7.1）


async def test_acp_gets_gateway_address_and_subject_key() -> None:
    catalog = _FakeCatalog(_cfg(), [_tool("srv", "search")])
    user = uuid.uuid4()
    servers, notices = await cli_mcp_servers(
        ["mcp:srv:search"],
        catalog,
        user_id=user,
        digests={},
        drift_policy="warn",
        access=ACCESS,
    )
    assert notices == []
    assert servers == [
        {
            "type": "http",
            "name": "srv",
            "url": "http://gateway/mcp/srv",
            # ★ ACP 的 headers 是数组；Pod 里只有主体 Key，没有网关凭据、后端凭据
            "headers": [
                {"name": "Authorization", "value": "Bearer mk-test"},
                {"name": "X-Uid", "value": str(user)},
            ],
        }
    ]


async def test_acp_unreviewed_tools_are_left_to_the_gateway() -> None:
    """复核由网关按工具执行：服务里有工具待复核，服务照样下发（CLI 拿不到那个工具）。"""
    catalog = _FakeCatalog(
        _cfg(review_required=True), [_tool("srv", "search"), _tool("srv", "other")]
    )
    servers, notices = await cli_mcp_servers(
        ["mcp:srv:search"],
        catalog,
        user_id=uuid.uuid4(),
        digests={},
        drift_policy="warn",
        access=ACCESS,
    )
    assert [s["name"] for s in servers] == ["srv"]
    assert notices == []


async def test_acp_skips_services_without_permission_or_key() -> None:
    catalog = _FakeCatalog(_cfg(), [_tool("srv", "search")])
    kw: dict[str, Any] = dict(user_id=uuid.uuid4(), digests={}, drift_policy="warn")
    no_key = AgentAccess(subject="u", servers={"srv": frozenset({"search"})}, key_status="blocked")
    servers, notices = await cli_mcp_servers(["mcp:srv:search"], catalog, access=no_key, **kw)
    assert servers == [] and notices[0][1]["reason"] == "no_key"
    forbidden = AgentAccess(subject="u", servers={}, key="k")
    servers, notices = await cli_mcp_servers(["mcp:srv:search"], catalog, access=forbidden, **kw)
    assert servers == [] and notices[0][1]["reason"] == "forbidden"
    with pytest.raises(McpUnavailable, match="未在 MCP 网关注册"):
        await cli_mcp_servers(["mcp:nope:x"], catalog, access=ACCESS, **kw)


# ═══════════════════════════════════════════════ 保存时记录 MCP 指纹


@pytest.fixture
def mcp_catalog(monkeypatch: pytest.MonkeyPatch) -> _FakeCatalog:
    """保存时读的目录（生产是 MCP 网关的元数据）：换成内存替身。"""
    from atlas_agent.services import spec_refs

    catalog = _FakeCatalog(_cfg(), [_tool("srv", "search")])

    async def fake(_settings: Any, _redis: Any) -> _FakeCatalog:
        return catalog

    monkeypatch.setattr(spec_refs, "make_mcp_catalog", fake)
    return catalog


async def test_save_records_digest_and_rejects_unknown_tools(mcp_catalog: _FakeCatalog) -> None:
    settings = _settings()
    out = await _pin(_spec(tool_names=["mcp:srv:search"]), settings=settings, redis=None)
    assert out.mcp_tool_digests == {"mcp:srv:search": mcp_catalog.snap.tools[0].digest}

    # 客户端声称的指纹不算数
    claimed = _spec(tool_names=["mcp:srv:search"], mcp_tool_digests={"x": "y"})
    out = await _pin(claimed, settings=settings, redis=None)
    assert "x" not in out.mcp_tool_digests

    with pytest.raises(InvalidReference, match="没有工具"):
        await _pin(_spec(tool_names=["mcp:srv:missing"]), settings=settings, redis=None)
    with pytest.raises(InvalidReference, match="未在 MCP 网关注册"):
        await _pin(_spec(tool_names=["mcp:unknown:x"]), settings=settings, redis=None)


async def test_save_without_gateway_is_a_dependency_error() -> None:
    from atlas_agent.errors import DependencyUnavailable

    # 没配 MCP 网关：不能确认工具存在就写进快照
    with pytest.raises(DependencyUnavailable, match="MCP 网关"):
        await _pin(_spec(tool_names=["mcp:srv:search"]), settings=_settings(), redis=None)


# ═══════════════════════════════════════════════ 使用量（事务内，最后回滚）


async def test_skill_usage_is_counted_once_per_run_in_rolled_back_tx() -> None:
    from atlas_agent.db.models import Agent, AgentVersion, Run, RunEvent
    from atlas_agent.db.session import get_sessionmaker
    from atlas_agent.repositories.skill_usage import SkillUsageRepository

    today = date(2026, 10, 5)
    async with get_sessionmaker()() as session:
        try:
            agent = Agent(
                slug=f"usage-{uuid.uuid4().hex[:8]}", name="u", created_by_uuid=uuid.uuid4()
            )
            session.add(agent)
            await session.flush()
            version = AgentVersion(
                agent_uuid=agent.agent_uuid, version=1, spec={}, created_by_uuid=uuid.uuid4()
            )
            session.add(version)
            await session.flush()
            thread_id = uuid.uuid4()
            runs = []
            for i, status in enumerate(("succeeded", "failed")):
                run = Run(
                    thread_uuid=thread_id,
                    agent_version_uuid=version.agent_version_uuid,
                    status=status,
                )
                session.add(run)
                await session.flush()
                runs.append(run)
                for j in range(2):  # 同一 run 两条 skill.loaded（两段）只算一次
                    session.add(
                        RunEvent(
                            thread_uuid=thread_id,
                            thread_seq=i * 10 + j + 1,
                            run_uuid=run.run_uuid,
                            seq=j + 1,
                            ts=datetime.now(UTC),
                            type="skill.loaded",
                            data={"slug": "demo", "version": 2},
                        )
                    )
            # 第一个 run 还用了另一个技能：一条语句记两个技能
            session.add(
                RunEvent(
                    thread_uuid=thread_id,
                    thread_seq=30,
                    run_uuid=runs[0].run_uuid,
                    seq=3,
                    ts=datetime.now(UTC),
                    type="skill.loaded",
                    data={"slug": "other", "version": 1},
                )
            )
            await session.flush()
            repo = SkillUsageRepository(session)
            await repo.record_run(runs[0].run_uuid, succeeded=True, day=today)
            await repo.record_run(runs[1].run_uuid, succeeded=False, day=today)
            summary = await repo.summary(days=1, today=today)
            rows = [r for r in summary if r["agent_id"] == agent.agent_uuid]
            assert rows == [
                {
                    "slug": "demo",
                    "version": 2,
                    "agent_id": agent.agent_uuid,
                    "loads": 2,
                    "completed_runs": 1,
                },
                {
                    "slug": "other",
                    "version": 1,
                    "agent_id": agent.agent_uuid,
                    "loads": 1,
                    "completed_runs": 1,
                },
            ]
        finally:
            await session.rollback()


def test_events_are_json_serializable() -> None:
    """新事件的 data 要能原样进 Redis Stream / run_event。"""
    for kind, data in [
        (EventType.SKILL_LOADED, {"slug": "a", "version": 1, "call_id": "c"}),
        (EventType.MCP_TOOL_DRIFT, {"tool": "mcp:s:t", "action": "used"}),
    ]:
        assert json.loads(json.dumps({"type": kind.value, "data": data}))["type"] == kind.value


async def test_skill_client_reads_for_the_tenant_not_the_user() -> None:
    """读技能目录、装技能只带租户和本应用：技能应用不按使用者的「技能」应用权限判（运营中心刚开通的
    企业的首个管理员没有技能应用使用权，也要读得到自己智能体的技能）。"""
    from atlas_agent.outbound import CallIdentity, current_identity, use_identity
    from atlas_agent.skills.client import SkillClient

    seen: list[httpx.Headers] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return httpx.Response(200, json=[])

    tenant = uuid.uuid4()
    before = current_identity()
    use_identity(CallIdentity(uid=uuid.uuid4(), auth_uid=uuid.uuid4(), tenant_id=str(tenant)))
    try:
        client = SkillClient("http://skill", transport=httpx.MockTransport(handle))
        await client.get("/internal/skills/catalog")
        await client.post("/internal/market/install", {"skills": ["browser"]})
    finally:
        use_identity(before)
    for headers in seen:
        assert headers["x-tenant-id"] == str(tenant)
        assert "x-caller-app" in headers
        assert "x-uid" not in headers and "x-auth-uid" not in headers
