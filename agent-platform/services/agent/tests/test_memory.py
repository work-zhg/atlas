from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.db.models import MemoryBackfill, MemoryUserSetting, Message, Thread, ThreadMemory
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.memory import Backfiller, MemoryClient, MemoryRuntime
from atlas_agent.settings import Settings
from atlas_engine.contracts import EntryKind, Outcome, ToolEffect
from atlas_engine.contracts.ledger import text_of
from atlas_engine.runtime.tool_registry import MEMORY_TOOL
from sqlalchemy import delete, select

from tests.fakes import TurnModel, bind_service_model, says, unbind_service_model

MEMORY_DB = "atlas_memory_test"
MEMORY_URL = f"postgresql+asyncpg://unit-test.invalid/{MEMORY_DB}"


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 26, hour, minute, tzinfo=UTC)


class OwnerOnly:
    def __init__(self) -> None:
        self.owners: dict[str, str] = {}

    async def level(self, user_id: str, data_code: str, data_id: str) -> str:
        return "OWNER" if self.owners.get(data_id) == user_id else "NONE"

    async def accessible(self, user_id: str, data_code: str, min_level: str = "READ") -> Any:
        return {d for d, u in self.owners.items() if u == user_id}, "NONE"

    async def register(self, data_code: str, data_id: str, data_name: str, owner: str) -> bool:
        if data_id in self.owners:
            return False
        self.owners[data_id] = owner
        return True

    async def cleanup(self, data_code: str, data_id: str) -> None:
        self.owners.pop(data_id, None)


@pytest.fixture(scope="module", autouse=True)
def _memory_database() -> Iterator[None]:
    saved = os.environ.get("ATLAS_MEMORY_DATABASE_URL")
    os.environ["ATLAS_MEMORY_DATABASE_URL"] = MEMORY_URL
    from atlas_memory.settings import get_settings as memory_settings

    memory_settings.cache_clear()
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("ATLAS_MEMORY_DATABASE_URL", None)
        else:
            os.environ["ATLAS_MEMORY_DATABASE_URL"] = saved
        memory_settings.cache_clear()


def _uc_finds_everyone(request: httpx.Request) -> httpx.Response:
    uid = request.url.path.split("/")[-2]
    tenant = request.headers.get("x-tenant-id")
    user = {"id": uid, "status": "active", "tenant_id": tenant}
    return httpx.Response(200, json={"can_access": True, "permissions": [], "user": user})


@pytest.fixture
async def memory_app() -> AsyncIterator[Any]:
    from atlas_memory.api.app import create_app as create_memory_app
    from atlas_memory.db.session import get_engine
    from atlas_memory.db.session import get_sessionmaker as memory_sessions
    from atlas_memory.instance.registry import InstanceRegistry

    async with memory_sessions()() as session:
        await InstanceRegistry(session).define_scope(
            code="user",
            description="用户",
            key_fields=["uid"],
            check_permission=True,
            data_code=None,
            actor="test",
        )
        await session.commit()
    app = create_memory_app(perms=OwnerOnly(), uc_transport=httpx.MockTransport(_uc_finds_everyone))
    yield app
    await get_engine().dispose()
    get_engine.cache_clear()
    memory_sessions.cache_clear()


def _settings(**kw: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        memory_base_url="http://memory",
        memory_topic_max_chars=kw.pop("memory_topic_max_chars", 200),
        **kw,
    )


@pytest.fixture
def owners() -> list[UUID]:
    return []


@pytest.fixture
async def rt(memory_app: Any, owners: list[UUID]) -> AsyncIterator[MemoryRuntime]:
    client = MemoryClient("http://memory", transport=httpx.ASGITransport(app=memory_app))
    runtime = MemoryRuntime(_settings(), get_sessionmaker(), client)
    await bind_service_model("memory_backfill", "claude-haiku-4-5")
    yield runtime
    await unbind_service_model("memory_backfill")
    async with get_sessionmaker()() as session:
        await session.execute(delete(ThreadMemory).where(ThreadMemory.thread_uuid.in_(owners)))
        await session.execute(
            delete(MemoryUserSetting).where(MemoryUserSetting.user_uuid.in_(owners))
        )
        await session.execute(delete(MemoryBackfill).where(MemoryBackfill.user_uuid.in_(owners)))
        await session.execute(delete(Message).where(Message.thread_uuid.in_(owners)))
        await session.execute(delete(Thread).where(Thread.thread_uuid.in_(owners)))
        await session.commit()


def new_thread(owners: list[UUID], owner: UUID | None = None, **kw: Any) -> SimpleNamespace:
    owner = owner or uuid4()
    thread = SimpleNamespace(
        thread_uuid=uuid4(),
        memory="on",
        created_by_uuid=owner,
        compact_count=0,
        parent_thread_uuid=None,
        **kw,
    )
    owners += [owner, thread.thread_uuid]
    return thread


async def seed(
    rt: MemoryRuntime,
    owner: UUID,
    topic: str,
    contents: list[str],
    *,
    resident: bool = False,
    when: datetime | None = None,
    source: str = "user",
    origin: dict[str, Any] | None = None,
) -> list[int]:
    scope = rt.user_scope(owner)
    await rt.register(owner)
    if topic not in {t.code for t in await rt.client.catalog(scope, as_user=owner)}:
        await rt.client.create_topic(
            scope, topic, f"{topic} 相关", attrs={"resident": resident}, as_user=owner
        )
    numbers = []
    for content in contents:
        r = await rt.client.write(
            scope,
            topic=topic,
            content=content,
            remove=[],
            occurred_at=when or at(9),
            source=source,
            origin=origin,
            idempotency_key=None,
            as_user=owner,
        )
        numbers.append(int(r["added"]["number"]))
    return numbers


async def turn(rt: MemoryRuntime, thread: Any, **kw: Any) -> Any:
    kw.setdefault("run_id", uuid4())
    kw.setdefault("writable", False)
    kw.setdefault("occurred_at", at(12))
    return await rt.turn(thread, **kw)


async def test_first_turn_builds_resident_block(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "沟通偏好", ["回复使用中文", "技术术语保留英文"], resident=True)
    await seed(rt, owner, "编码-java", ["不使用 Lombok"])
    mt = await turn(rt, thread)
    assert mt is not None
    assert "沟通偏好（常驻）" in mt.block
    assert "- 回复使用中文（2026-10-26）#1" in mt.block
    assert "编码-java：编码-java 相关（1 条" in mt.block
    assert "不使用 Lombok" not in mt.block
    assert [t.name for t in mt.tools()] == ["load_memory"]
    state = await rt.state(thread.thread_uuid)
    assert state is not None and state.registered_at is not None
    assert state.snapshot["block"] in mt.block
    assert set(state.known["user"]) == {"沟通偏好"}


async def test_snapshot_reused_and_updates_reminded(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "沟通偏好", ["回复使用中文"], resident=True)
    first = await turn(rt, thread)
    await seed(rt, owner, "沟通偏好", ["不要用表情符号"])
    await seed(rt, owner, "工具偏好", ["JS 项目用 bun"])
    second = await turn(rt, thread)
    assert second.block == first.block
    [(name, mark, body)] = second.reminders()
    assert name == "memory_updates"
    assert (await turn(rt, thread)).reminders() == [(name, mark, body)]
    assert "用户 · 沟通偏好：有更新" in body
    assert "用户 · 工具偏好：新主题" in body


@pytest.mark.parametrize("reason", ["compaction", "reopened", "user"])
async def test_snapshot_refreshes_only_when_the_opening_is_rebuilt(
    rt: MemoryRuntime, owners: list[UUID], reason: str
) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "沟通偏好", ["回复使用中文"], resident=True)
    await turn(rt, thread)
    await seed(rt, owner, "沟通偏好", ["不要用表情符号"])
    if reason == "user":
        await rt.bump_epoch(owner)
        refreshed = await turn(rt, thread)
    else:
        refreshed = await turn(rt, thread, reopening=reason)
    assert "不要用表情符号" in refreshed.block
    assert refreshed.reminders() == []


async def test_refreshing_after_a_compaction_changes_the_turn_in_place(
    rt: MemoryRuntime, owners: list[UUID]
) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "沟通偏好", ["回复使用中文"], resident=True)
    mt = await turn(rt, thread)
    await seed(rt, owner, "沟通偏好", ["不要用表情符号"])
    block = await mt.refresh()
    assert block == mt.block and "不要用表情符号" in block
    assert mt.reminders() == []


async def test_rebuild_loads_all_changed_topics_at_once(
    rt: MemoryRuntime, owners: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    send = rt.client._call

    async def counted(method: str, path: str, **kw: Any) -> Any:
        calls.append(f"{method} {path.rsplit('/', 2)[-2]}/{path.rsplit('/', 1)[-1]}")
        return await send(method, path, **kw)

    monkeypatch.setattr(rt.client, "_call", counted)
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    for i in range(6):
        await seed(rt, owner, f"主题{i}", [f"内容 {i}"], resident=True)
    await seed(rt, owner, "空的", [], resident=True)
    calls.clear()
    first = await turn(rt, thread)
    assert calls.count("POST topics/batch") == 1
    assert all(f"内容 {i}" in first.block for i in range(6))

    await rt.bump_epoch(owner)
    calls.clear()
    again = await turn(rt, thread)
    assert "POST topics/batch" not in calls
    assert again.block == first.block


async def test_resident_budget_demotes_topics(rt: MemoryRuntime, owners: list[UUID]) -> None:
    rt.settings.memory_resident_budget_chars = 10
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "身份", ["后端工程师"], resident=True)
    await seed(rt, owner, "沟通偏好", ["回复使用中文，技术术语保留英文"], resident=True)
    mt = await turn(rt, thread)
    assert "身份（常驻）" in mt.block
    assert "沟通偏好：沟通偏好 相关（常驻，超出预算改为按需" in mt.block


async def test_load_then_unchanged(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "编码-java", ["不使用 Lombok", "单元测试用 JUnit 5"])
    mt = await turn(rt, thread)
    loaded = (await mt._load("编码-java")).content
    assert "主题 [用户 · 编码-java] 共 2 条" in loaded
    assert "- 不使用 Lombok（2026-10-26）#1" in loaded
    again = (await mt._load("编码-java")).content
    assert "已在上下文中，没有变化" in again
    gone = await mt._load("编码-go")
    assert gone.outcome is Outcome.NOT_RUN and "没有主题 编码-go" in gone.content


async def test_reload_clears_update_reminder(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "编码-java", ["不使用 Lombok"])
    mt = await turn(rt, thread)
    await mt._load("编码-java")
    await seed(rt, owner, "编码-java", ["单元测试用 JUnit 5"])
    mt2 = await turn(rt, thread)
    assert "编码-java：有更新" in mt2.reminders()[0][2]
    await mt2._load("编码-java")
    assert mt2.reminders() == []


async def test_save_requires_seeing_topic_first(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "工具偏好", ["用 pnpm"])
    mt = await turn(rt, thread, writable=True)
    assert [t.name for t in mt.tools()] == ["load_memory", "save_memory", "forget_memory"]
    assert "## 记忆的写入" in mt.block
    first = await mt._save("工具偏好", "2026-10 起 JS 项目改用 bun", replaces=[1])
    assert first.outcome is Outcome.NOT_RUN and first.artifact is None
    assert "这次没有保存" in first.content and "- 用 pnpm（2026-10-26）#1" in first.content
    kept = await mt._save("工具偏好", "2026-10 起 JS 项目改用 bun", replaces=[1])
    assert kept.outcome is Outcome.DONE
    assert kept.content == "已记住 #2（用户 · 工具偏好），取代了 #1。"
    assert kept.artifact["memory"]["number"] == 2 and kept.artifact["memory"]["removed"] == [1]
    assert kept.artifact["memory"]["revision"]
    assert mt.reminders() == []
    _, entries = await rt.client.load(rt.user_scope(owner), "工具偏好", as_user=owner)
    [entry] = entries
    assert entry.source == "agent"
    assert entry.origin == {"thread": str(thread.thread_uuid), "run": str(mt.run_id)}
    assert entry.occurred_at.startswith("2026-10-26T12:00")


async def test_save_creates_topic(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    mt = await turn(rt, thread, writable=True)
    refused = await mt._save("沟通偏好", "回复使用中文")
    assert "新建主题要给出 topic_description" in refused.content
    done = await mt._save(
        "沟通偏好", "回复使用中文", topic_description="怎么回复：语言、格式", resident=True
    )
    assert done.content == "已记住 #1（用户 · 沟通偏好）。"
    owner = thread.created_by_uuid
    topics = await rt.client.catalog(rt.user_scope(owner), as_user=owner)
    assert [(t.code, t.resident) for t in topics] == [("沟通偏好", True)]


async def test_save_discarded_when_newer_info_exists(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "项目约定", ["测试命令是 make test"], when=at(13))
    mt = await turn(rt, thread, writable=True, occurred_at=at(10))
    await mt._load("项目约定")
    late = await mt._save("项目约定", "测试命令是 tox", replaces=[1])
    assert late.outcome is Outcome.NOT_RUN and late.artifact is None
    assert "已有更新的信息" in late.content and "#1 现在是 #1" in late.content
    again = await mt._save("项目约定", "测试命令是 tox", replaces=[1])
    assert "这次没有保存：写入前要先看过" in again.content


async def test_saving_the_same_thing_again_after_a_break_adds_nothing(
    rt: MemoryRuntime, owners: list[UUID]
) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "身份", ["后端工程师"])
    mt = await turn(rt, thread, writable=True)
    await mt._load("身份")
    first = await mt._save("身份", "在杭州")
    assert first.content.startswith("已记住 #2")
    again = await mt._save("身份", "在杭州")
    assert again.outcome is Outcome.DONE and "已经记着了：#2" in again.content
    _, entries = await rt.client.load(rt.user_scope(owner), "身份", as_user=owner)
    assert [e.content for e in entries] == ["后端工程师", "在杭州"]


async def test_forget(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "身份", ["用 Java"])
    mt = await turn(rt, thread, writable=True)
    gone = await mt._forget([1])
    assert gone.content == "已遗忘 #1。"
    assert gone.artifact["memory"]["action"] == "forgotten"
    assert "没有条目 #9" in (await mt._forget([9])).content


async def test_pause_and_write_limit(rt: MemoryRuntime, owners: list[UUID]) -> None:
    rt.settings.memory_max_writes_per_run = 1
    thread = new_thread(owners)
    mt = await turn(rt, thread, writable=True)
    await mt._save("身份", "后端工程师", topic_description="身份与背景")
    limited = await mt._save("身份", "在杭州")
    assert "本轮写入次数已达上限" in limited.content
    await rt.set_paused(thread.created_by_uuid, True)
    paused = await mt._forget([1])
    assert paused.content == "用户已暂停记忆写入，这次没有保存。"


async def test_subagent_is_read_only(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    thread.parent_thread_uuid = uuid4()
    mt = await turn(rt, thread, writable=True)
    assert [t.name for t in mt.tools()] == ["load_memory"]
    assert "## 记忆的写入" not in mt.block


async def test_memory_off_and_unavailable(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    thread.memory = "off"
    assert await turn(rt, thread) is None

    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    down = MemoryRuntime(
        rt.settings,
        rt.sessionmaker,
        MemoryClient("http://memory", transport=httpx.MockTransport(refuse)),
    )
    without = await turn(down, new_thread(owners))
    assert without is not None and not without.available
    assert without.block == "" and without.reminders() == []


async def test_identity_is_the_session_owner(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "身份", ["后端工程师"])
    stranger = uuid4()
    from atlas_agent.memory import MemoryRejected

    with pytest.raises(MemoryRejected) as err:
        await rt.client.catalog(rt.user_scope(owner), as_user=stranger)
    assert err.value.code == "NO_PERMISSION"


async def test_reregisters_after_instance_purged(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = new_thread(owners)
    owner = thread.created_by_uuid
    await seed(rt, owner, "身份", ["后端工程师"])
    await turn(rt, thread)
    await rt.client.purge_instance(rt.user_scope(owner), as_user=owner)
    await rt.bump_epoch(owner)
    mt = await turn(rt, thread)
    assert mt is not None and "（还没有任何记忆）" in mt.block


async def test_memory_tools_skip_approval(rt: MemoryRuntime, owners: list[UUID]) -> None:
    mt = await turn(rt, new_thread(owners), writable=True)
    assert {t.name: t.effect for t in mt.tools()} == {
        "load_memory": ToolEffect.READ,
        "save_memory": ToolEffect.PLAN,
        "forget_memory": ToolEffect.PLAN,
    }
    assert MEMORY_TOOL == "memory"


class FakeModel(TurnModel):
    def __init__(self, replies: list[Any]) -> None:
        said = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        super().__init__([[says(text)] for text in said])

    def __call__(self, *_a: Any, **_kw: Any) -> FakeModel:
        return self

    @property
    def prompts(self) -> list[str]:
        return [text_of(request.entries[-1].content) for request in self.seen]


async def make_session(
    owners: list[UUID], lines: list[tuple[str, str, datetime]], owner: UUID | None = None
) -> Thread:
    owner = owner or uuid4()
    thread = Thread(
        thread_uuid=uuid4(),
        agent_uuid=uuid4(),
        title="t",
        created_by_uuid=owner,
        memory="on",
        workspace_dir="t",
        updated_at=datetime.now(UTC) - timedelta(hours=2),
    )
    owners += [owner, thread.thread_uuid]
    async with get_sessionmaker()() as session:
        session.add(thread)
        for seq, (role, body, when) in enumerate(lines, 1):
            session.add(
                Message(
                    thread_uuid=thread.thread_uuid,
                    seq=seq,
                    kind=EntryKind.REPLY if role == "assistant" else EntryKind.USER,
                    content=[{"type": "text", "text": body}],
                    created_at=when,
                )
            )
        await session.commit()
    return thread


def backfiller(rt: MemoryRuntime, model: FakeModel) -> Backfiller:
    return Backfiller(rt, model, lambda: None)


async def test_backfill_writes_what_agent_missed(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = await make_session(
        owners,
        [
            ("user", "以后回复都用中文，技术术语保留英文就行，这个请一直这样。", at(10)),
            ("assistant", "好的，明白。", at(10, 1)),
        ],
    )
    owner = thread.created_by_uuid
    await rt.register(owner)
    model = FakeModel(
        [
            {
                "writes": [
                    {
                        "topic": "沟通偏好",
                        "new_topic": {"description": "怎么回复：语言、格式", "resident": True},
                        "content": "回复使用中文，技术术语保留英文",
                        "replaces": [],
                        "evidence": 1,
                    },
                    {"topic": "沟通偏好", "content": "助手说的不算", "evidence": 2},
                ]
            }
        ]
    )
    result = await backfiller(rt, model).process(thread.thread_uuid)
    assert [w["content"] for w in result.written] == ["回复使用中文，技术术语保留英文"]
    assert "[1] 用户（2026-10-26 10:00）：以后回复都用中文" in model.prompts[0]
    _, entries = await rt.client.load(rt.user_scope(owner), "沟通偏好", as_user=owner)
    [entry] = entries
    assert entry.source == "backfill"
    assert entry.occurred_at.startswith("2026-10-26T10:00")
    state = await rt.state(thread.thread_uuid)
    assert state is not None and state.backfill_upto == at(10, 1)
    async with get_sessionmaker()() as session:
        notes = (
            (
                await session.execute(
                    select(MemoryBackfill).where(MemoryBackfill.thread_uuid == thread.thread_uuid)
                )
            )
            .scalars()
            .all()
        )
    assert len(notes) == 1 and notes[0].written[0]["number"] == entry.number
    again = await backfiller(rt, FakeModel([])).process(thread.thread_uuid)
    assert again.skipped == "no_new_content"


async def test_backfill_respects_protected_entries(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = await make_session(owners, [("user", "我现在改用 Go 了，Java 不怎么写了。", at(10))])
    owner = thread.created_by_uuid
    [mine] = await seed(rt, owner, "身份", ["主要写 Java"], source="user")
    [agent_now] = await seed(
        rt, owner, "身份", ["在杭州"], source="agent", origin={"thread": str(thread.thread_uuid)}
    )
    [older] = await seed(rt, owner, "身份", ["用 VS Code"], source="backfill")
    model = FakeModel(
        [
            {
                "writes": [
                    {"topic": "身份", "content": "主要写 Go", "replaces": [mine], "evidence": 1},
                    {"topic": "身份", "content": "在上海", "replaces": [agent_now], "evidence": 1},
                    {"topic": "身份", "content": "用 GoLand", "replaces": [older], "evidence": 1},
                ]
            }
        ]
    )
    result = await backfiller(rt, model).process(thread.thread_uuid)
    assert [(w["content"], w["removed"]) for w in result.written] == [("用 GoLand", [older])]
    assert f"[#{mine} 用户亲自" in model.prompts[0]
    assert "Agent 写入 · 本会话" in model.prompts[0]


async def test_backfill_paused_advances_without_writing(
    rt: MemoryRuntime, owners: list[UUID]
) -> None:
    thread = await make_session(owners, [("user", "记住：我讨厌在回复里看到表情符号。", at(10))])
    await rt.set_paused(thread.created_by_uuid, True)
    result = await backfiller(rt, FakeModel([])).process(thread.thread_uuid)
    assert result.skipped == "paused"
    state = await rt.state(thread.thread_uuid)
    assert state is not None and state.backfill_upto == at(10)


async def test_backfill_splits_oversized_topic(rt: MemoryRuntime, owners: list[UUID]) -> None:
    rt.settings.memory_topic_max_chars = 20
    thread = await make_session(owners, [("assistant", "好", at(10))])
    owner = thread.created_by_uuid
    numbers = await seed(
        rt,
        owner,
        "编码",
        ["Java 偏好构造器注入", "JS 项目用 bun 管理依赖", "Java 不使用 Lombok"],
        resident=True,
    )
    model = FakeModel(
        [
            {
                "groups": [
                    {
                        "code": "编码-java",
                        "description": "Java",
                        "entries": [numbers[0], numbers[2]],
                    },
                    {"code": "编码-js", "description": "JS", "entries": [numbers[1]]},
                ]
            }
        ]
    )
    result = await backfiller(rt, model).process(thread.thread_uuid)
    assert result.split == [{"scope": "user", "topic": "编码", "into": ["编码-java", "编码-js"]}]
    topics = await rt.client.catalog(rt.user_scope(owner), as_user=owner)
    assert [(t.code, t.resident) for t in topics] == [("编码-java", True), ("编码-js", True)]


async def test_backfill_unsplittable_topic_is_left_alone(
    rt: MemoryRuntime, owners: list[UUID]
) -> None:
    rt.settings.memory_topic_max_chars = 10
    thread = await make_session(owners, [("assistant", "好", at(10))])
    owner = thread.created_by_uuid
    await seed(rt, owner, "工具", ["包管理用 pnpm", "构建用 vite"])
    result = await backfiller(rt, FakeModel([{"groups": []}])).process(thread.thread_uuid)
    assert result.split == []
    topics = await rt.client.catalog(rt.user_scope(owner), as_user=owner)
    assert [t.code for t in topics] == ["工具"]


async def test_backfill_failures_back_off(rt: MemoryRuntime, owners: list[UUID]) -> None:
    rt.settings.memory_backfill_max_failures = 2
    thread = await make_session(owners, [("user", "记住：周报每周五下午四点前发。", at(10))])
    await rt.register(thread.created_by_uuid)
    with pytest.raises(ValueError):
        await backfiller(rt, FakeModel(["不是 JSON"])).process(thread.thread_uuid)
    state = await rt.state(thread.thread_uuid)
    assert state is not None and state.backfill_failures == 1 and state.backfill_seen is None
    with pytest.raises(ValueError):
        await backfiller(rt, FakeModel(["还不是"])).process(thread.thread_uuid)
    state = await rt.state(thread.thread_uuid)
    assert state is not None and state.backfill_failures == 0
    assert state.backfill_seen is not None
    assert state.backfill_upto is None


async def test_due_threads(rt: MemoryRuntime, owners: list[UUID]) -> None:
    thread = await make_session(owners, [("user", "记住：周报每周五发。", at(10))])
    filler = backfiller(rt, FakeModel([{"writes": []}]))
    assert (thread.thread_uuid, thread.tenant_uuid) in await filler.due_threads()
    await filler.process(thread.thread_uuid)
    assert thread.thread_uuid not in [t for t, _ in await filler.due_threads()]


@pytest.fixture
async def api(rt: MemoryRuntime) -> AsyncIterator[httpx.AsyncClient]:
    from atlas_agent.api.app import create_app

    from tests.fake_uc import AS_USER

    app = create_app()
    app.state.memory = rt
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as client:
        yield client


async def test_manage_api(api: httpx.AsyncClient, owners: list[UUID]) -> None:
    from tests.fake_uc import TEST_USER

    owners.append(UUID(TEST_USER))
    r = await api.get("/v1/memories/topics")
    assert r.status_code == 200, r.text
    assert r.json()["data"] == []
    r = await api.post(
        "/v1/memories/entries",
        json={"topic": "工具偏好", "content": "用 pnpm", "topic_description": "工具与命令"},
    )
    assert r.status_code == 201, r.text
    first = r.json()["number"]
    r = await api.patch(f"/v1/memories/entries/{first}", json={"content": "改用 bun"})
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["removed"] == [first]
    detail = (await api.get(f"/v1/memories/entries/{second['number']}")).json()
    assert [e["number"] for e in detail["chain"]] == [first, second["number"]]
    assert detail["entry"]["source"] == "user"
    revisions = (await api.get("/v1/memories/revisions", params={"limit": 1})).json()
    assert [r["added"] for r in revisions["data"]] == [[second["number"]]]
    assert revisions["total"] > 1
    r = await api.post(f"/v1/memories/revisions/{second['revision']}/undo")
    assert r.status_code == 204, r.text
    topic = (await api.get("/v1/memories/topics/工具偏好")).json()
    assert [e["content"] for e in topic["entries"]] == ["用 pnpm"]
    r = await api.patch("/v1/memories/topics/工具偏好", json={"resident": True})
    assert r.json()["resident"] is True
    r = await api.delete(f"/v1/memories/entries/{first}")
    assert r.status_code == 200 and first in r.json()["purged"]
    r = await api.put("/v1/memories/settings", json={"paused": True})
    assert r.json() == {"paused": True, "enabled": True}
    assert (await api.get("/v1/memories/backfills")).json() == {"data": []}
    assert (await api.delete("/v1/memories")).status_code == 204


async def test_manage_api_without_memory_service() -> None:
    from atlas_agent.api.app import create_app

    from tests.fake_uc import AS_USER

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test", headers=AS_USER
    ) as client:
        r = await client.get("/v1/memories/topics")
    assert r.status_code == 503
    assert r.json()["code"] == "MEMORY_NOT_ENABLED"
