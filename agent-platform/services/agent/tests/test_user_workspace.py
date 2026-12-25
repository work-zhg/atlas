from __future__ import annotations

import io
import zipfile
from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import UUID, uuid4

import boto3
import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.api.errors import install_errors
from atlas_agent.db.models import Run, Thread
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.domain.workspace_layout import (
    InvalidWorkspaceDir,
    WorkspaceLayout,
    normalize_workspace_dir,
)
from atlas_agent.params import RuntimeConfig, RuntimeKeys, WorkspaceLimits
from atlas_agent.providers.filesystem import PathEscape, UserFiles, make_user_files
from atlas_agent.providers.filesystem.legacy import purge_legacy_workspaces
from atlas_agent.settings import Settings, get_settings
from botocore.exceptions import ClientError, ConnectTimeoutError
from fastapi import FastAPI
from httpx import ASGITransport
from moto import mock_aws
from sqlalchemy import select

from tests.fake_uc import AS_USER, TEST_USER

BUCKET = "atlas-test"
USER = "u-test"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Q3 销售分析", "Q3 销售分析"),
        ("/Q3 销售分析/", "Q3 销售分析"),
        ("a//b/./c", "a/b/c"),
        ("前端原型/登录页", "前端原型/登录页"),
    ],
)
def test_user_given_dirs_are_normalized(raw: str, expected: str) -> None:
    assert normalize_workspace_dir(raw) == expected


@pytest.mark.parametrize(
    "bad", ["", "/", " ", ".", "../x", "a/../../b", ".atlas", "a/.hidden", "a\\b", "a\x00"]
)
def test_bad_dirs_are_rejected(bad: str) -> None:
    with pytest.raises(InvalidWorkspaceDir):
        normalize_workspace_dir(bad)


def test_layout_puts_the_workspace_under_files() -> None:
    layout = WorkspaceLayout.of("u", "t", "Q3 分析/report")
    assert layout.workspace == "files/Q3 分析/report"
    assert layout.workdir == "/data/files/Q3 分析/report"
    assert layout.atlas_dir == "files/Q3 分析/report/.atlas/t"
    assert layout.key(layout.workspace) == "u/files/Q3 分析/report"
    assert WorkspaceLayout.of("u", "t", "").workspace == "files"


def test_workspace_limits_are_runtime_config_keys() -> None:
    keys = RuntimeKeys.of(Settings(workspace_upload_max_mb=7, workspace_quota_mb=0))  # type: ignore[call-arg]
    names = {k.name: k.default for k in keys.all()}
    assert names["workspace.upload_max_mb"] == 7
    assert names["capacity.storage_mb_per_person"] == 0


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def files(s3: Any) -> UserFiles:
    settings = Settings(oss_bucket=BUCKET)  # type: ignore[call-arg]
    uf = make_user_files(settings, USER)
    assert uf is not None
    return uf


def _put(s3: Any, rel: str, body: bytes = b"x") -> None:
    s3.put_object(Bucket=BUCKET, Key=f"{USER}/files/{rel}", Body=body)


def test_list_dir_aggregates_one_level(s3: Any, files: UserFiles) -> None:
    _put(s3, "Q3/report/summary.md", b"12345")
    _put(s3, "Q3/analysis.py", b"123")
    _put(s3, "Q3/.atlas/t/x.txt", b"hidden")
    _put(s3, "年终汇报.pptx", b"ppt")
    s3.put_object(Bucket=BUCKET, Key=f"{USER}/files/空文件夹/", Body=b"")
    s3.put_object(Bucket=BUCKET, Key=f"{USER}/skills/a/1/SKILL.md", Body=b"skill")

    root = files.list_dir("")
    assert [(d["name"], d["files"], d["size"]) for d in root["dirs"]] == [
        ("Q3", 2, 8),
        ("空文件夹", 0, 0),
    ]
    assert [f["name"] for f in root["files"]] == ["年终汇报.pptx"]

    q3 = files.list_dir("Q3")
    assert [d["path"] for d in q3["dirs"]] == ["Q3/report"]
    assert [f["path"] for f in q3["files"]] == ["Q3/analysis.py"]
    assert [d["name"] for d in files.list_dir("Q3", hidden=True)["dirs"]] == [".atlas", "report"]


def test_paths_cannot_escape_the_file_space(files: UserFiles) -> None:
    for bad in ("../skills", "../../other-user/files", "a/../../x"):
        with pytest.raises(PathEscape):
            files.list_dir(bad)


async def test_upload_mkdir_move_delete(s3: Any, files: UserFiles) -> None:
    assert await files.put("报告/a.md", b"# a") == 3
    assert files.mkdir("报告/图") == "报告/图"
    assert files.is_dir("报告/图") and files.is_file("报告/a.md")

    assert files.move("报告/a.md", "报告/b.md") == "报告/b.md"
    assert not files.is_file("报告/a.md") and files.is_file("报告/b.md")
    assert files.move("报告", "汇报") == "汇报"
    keys = sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET, Prefix=USER)["Contents"])
    assert keys == [f"{USER}/files/汇报/b.md", f"{USER}/files/汇报/图/"]
    files.mkdir("另一个")
    with pytest.raises(FileExistsError):
        files.move("汇报", "另一个")
    with pytest.raises(PathEscape):
        files.move("汇报", "汇报/里面")

    await files.delete(["汇报"])
    assert not files.is_dir("汇报")
    with pytest.raises(FileNotFoundError):
        await files.delete(["汇报"])


class BrokenHead:
    def __init__(self, real: Any, error: Exception) -> None:
        self._real, self._error = real, error

    def head_object(self, **_: Any) -> Any:
        raise self._error

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def _refused(status: int, code: str) -> ClientError:
    return ClientError(
        {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}},  # type: ignore[typeddict-item]
        "HeadObject",
    )


@pytest.mark.parametrize(
    "error",
    [
        _refused(503, "503"),
        _refused(403, "403"),
        ConnectTimeoutError(endpoint_url="http://oss"),
    ],
    ids=["503", "403", "timeout"],
)
def test_storage_trouble_is_not_a_missing_file(s3: Any, files: UserFiles, error: Exception) -> None:
    _put(s3, "a.txt", b"NEW")
    _put(s3, "b.txt", b"PRECIOUS")
    files._s3 = BrokenHead(s3, error)

    for act in (
        lambda: files.move("a.txt", "b.txt"),
        lambda: files.is_file("b.txt"),
        lambda: files.mkdir("b.txt"),
    ):
        with pytest.raises(type(error)):
            act()
    left = {
        o["Key"]: s3.get_object(Bucket=BUCKET, Key=o["Key"])["Body"].read()
        for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"]
    }
    assert left == {f"{USER}/files/a.txt": b"NEW", f"{USER}/files/b.txt": b"PRECIOUS"}


async def test_storage_trouble_is_a_503_for_the_page() -> None:
    app = FastAPI()

    @app.get("/x")
    def x() -> None:
        raise _refused(500, "InternalError")

    install_errors(app)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as client:
        response = await client.get("/x")
    assert response.status_code == 503
    assert response.json()["message"].startswith("系统忙不过来了")


async def test_delete_several_lists_each_level_once(s3: Any, files: UserFiles) -> None:
    for rel in ("报告/a.md", "报告/a.md.bak", "报告/图/1.png", "报告/图片/2.png", "报告.md"):
        _put(s3, rel)
    files.mkdir("报告/空")

    assert files.kinds(["报告/a.md", "报告/图", "报告/空", "报告/没有", "报告.md"]) == (
        ["报告/a.md", "报告.md"],
        ["报告/图", "报告/空"],
    )
    await files.delete(["报告/a.md", "报告/图", "报告/空", "报告/没有"])
    keys = sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"])
    assert keys == sorted(
        f"{USER}/files/{rel}" for rel in ("报告/a.md.bak", "报告/图片/2.png", "报告.md")
    )


def test_files_in_several_dirs(s3: Any, files: UserFiles) -> None:
    for rel in ("根.md", "项目/a.md", "项目/资料/b.md", "项目/资料/深/c.md", "别的/d.md"):
        _put(s3, rel)
    files.mkdir("项目/空")
    assert files.files_in(["项目", "项目/资料", "项目/还没有"]) == ["项目/a.md", "项目/资料/b.md"]
    assert files.files_in([""]) == ["根.md"]
    assert files.files_in(["还没有"]) == []


async def test_hidden_paths_are_read_only(s3: Any, files: UserFiles) -> None:
    _put(s3, "Q3/.atlas/t/x.txt", b"x")
    with pytest.raises(PathEscape):
        await files.put("Q3/.atlas/t/y.txt", b"y")
    with pytest.raises(PathEscape):
        await files.delete(["Q3/.atlas"])
    with pytest.raises(PathEscape):
        files.move("Q3/.atlas", "Q3/atlas")
    with pytest.raises(PathEscape):
        files.mkdir(".secret")
    body, _ = files.open("Q3/.atlas/t/x.txt")
    assert body.read() == b"x"


def test_search_usage_and_zip(s3: Any, files: UserFiles) -> None:
    _put(s3, "Q3 报告/summary.md", b"12345")
    _put(s3, "Q3 报告/data/sales.csv", b"a,b")
    _put(s3, "其他/report.md", b"r")
    _put(s3, "其他/.atlas/t/report-hidden.md", b"h")

    found = files.search("report")
    assert [f["path"] for f in found["files"]] == ["其他/report.md"]
    assert [d["path"] for d in files.search("q3")["dirs"]] == ["Q3 报告"]

    assert files.usage() == (5 + 3 + 1 + 1, 4)

    data = b"".join(files.zip("Q3 报告"))
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert sorted(zf.namelist()) == ["data/sales.csv", "summary.md"]
        assert zf.read("summary.md") == b"12345"


def test_purge_deletes_only_the_old_layout(s3: Any) -> None:
    user, thread = str(uuid4()), str(uuid4())
    keep = [
        f"{user}/files/Q3/a.md",
        f"{user}/skills/x/1/SKILL.md",
        f"{user}/home/.claude/settings.json",
        "_skills/x/1/SKILL.md",
        f"not-a-user/{thread}/workspace/a.md",
    ]
    gone = [f"{user}/{thread}/workspace/a.md", f"{user}/{thread}/system/cli-home/x"]
    for k in keep + gone:
        s3.put_object(Bucket=BUCKET, Key=k, Body=b"x")

    dry = purge_legacy_workspaces(s3, BUCKET, dry_run=True)
    assert [(p.prefix, p.objects) for p in dry] == [(f"{user}/{thread}/", 2)]
    assert len(s3.list_objects_v2(Bucket=BUCKET)["Contents"]) == len(keep) + len(gone)

    purge_legacy_workspaces(s3, BUCKET, dry_run=False)
    left = sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"])
    assert left == sorted(keep)


@pytest.fixture
def oss(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        monkeypatch.setenv("OSS_BUCKET", BUCKET)
        get_settings.cache_clear()
        yield client
    get_settings.cache_clear()


@pytest.fixture
def limits(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    current = {"upload_max": 10 * 1024 * 1024, "quota": 0}

    async def fake(self: RuntimeConfig) -> WorkspaceLimits:
        return WorkspaceLimits(**current)

    monkeypatch.setattr(RuntimeConfig, "workspace_limits", fake)
    return current


@pytest.fixture
async def client(oss: Any, limits: dict[str, int]) -> AsyncIterator[httpx.AsyncClient]:
    transport = ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://t", headers=AS_USER) as c:
        yield c


async def _agent(client: httpx.AsyncClient) -> str:
    resp = await client.post(
        "/v1/agents",
        json={
            "slug": f"ws-{uuid4().hex[:8]}",
            "name": "工作空间",
            "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def test_thread_records_its_workspace_dir_at_creation(client: httpx.AsyncClient) -> None:
    agent = await _agent(client)
    given = await client.post("/v1/threads", json={"agent_id": agent, "workspace_dir": "/Q3 分析/"})
    assert given.status_code == 201, given.text
    assert given.json()["workspace_dir"] == "Q3 分析"

    auto = (await client.post("/v1/threads", json={"agent_id": agent})).json()
    other = (await client.post("/v1/threads", json={"agent_id": agent})).json()
    assert auto["workspace_dir"] == other["workspace_dir"] == "workspace"

    bad = await client.post("/v1/threads", json={"agent_id": agent, "workspace_dir": "../x"})
    assert bad.status_code == 400

    again = await client.get(f"/v1/threads/{given.json()['id']}")
    assert again.json()["workspace_dir"] == "Q3 分析"


async def test_subagent_threads_copy_the_parents_dir(client: httpx.AsyncClient) -> None:
    from atlas_agent.repositories.thread import ThreadRepository

    agent = await _agent(client)
    root = (
        await client.post("/v1/threads", json={"agent_id": agent, "workspace_dir": "Q3"})
    ).json()
    async with get_sessionmaker()() as session:
        child = await ThreadRepository(session).create(
            agent_id=UUID(agent),
            title="",
            created_by=UUID(TEST_USER),
            parent_thread_id=UUID(root["id"]),
            subagent_name="helper",
            workspace_dir="别的目录",
        )
        await session.commit()
        assert child.workspace_dir == "Q3"


async def test_workspace_api_roundtrip(client: httpx.AsyncClient, oss: Any) -> None:
    put = await client.put("/v1/workspace/files", params={"path": "Q3/a.md"}, content=b"# a")
    assert put.status_code == 201, put.text
    assert (await client.post("/v1/workspace/folders", json={"path": "Q3/图"})).status_code == 201

    root = (await client.get("/v1/workspace/entries")).json()
    assert [(d["name"], d["files"]) for d in root["dirs"]] == [("Q3", 1)]
    q3 = (await client.get("/v1/workspace/entries", params={"dir": "Q3"})).json()
    assert [d["name"] for d in q3["dirs"]] == ["图"] and [f["name"] for f in q3["files"]] == [
        "a.md"
    ]

    dl = await client.get("/v1/workspace/files/download", params={"path": "Q3/a.md"})
    assert dl.content == b"# a"
    z = await client.get("/v1/workspace/zip", params={"path": "Q3"})
    assert zipfile.ZipFile(io.BytesIO(z.content)).namelist() == ["a.md"]

    overview = (await client.get("/v1/workspace")).json()
    assert overview["configured"] and overview["used_bytes"] == 3 and overview["files"] == 1

    moved = await client.post("/v1/workspace/move", json={"src": "Q3/a.md", "dst": "Q3/b.md"})
    assert moved.json()["path"] == "Q3/b.md"
    there = await client.post("/v1/workspace/files/in", json={"dirs": ["", "Q3", "没有"]})
    assert there.json() == {"paths": ["Q3/b.md"]}
    assert (
        await client.post("/v1/workspace/delete", json={"paths": ["Q3", "没有"]})
    ).status_code == 204
    gone = await client.post("/v1/workspace/delete", json={"paths": ["Q3"]})
    assert gone.status_code == 404 and "Q3" in gone.json()["message"]
    assert (await client.get("/v1/workspace/entries")).json()["dirs"] == []
    await client.put("/v1/workspace/files", params={"path": "x.md"}, content=b"x")
    keys = [o["Key"] for o in oss.list_objects_v2(Bucket=BUCKET)["Contents"]]
    assert keys == [f"{TEST_USER}/files/x.md"]
    assert (await client.post("/v1/workspace/preview")).json()["base_url"].endswith("/")


async def test_dirs_used_by_threads_cannot_be_renamed(client: httpx.AsyncClient) -> None:
    agent = await _agent(client)
    await client.put("/v1/workspace/files", params={"path": "项目/Q3/a.md"}, content=b"a")
    t = (
        await client.post(
            "/v1/threads", json={"agent_id": agent, "workspace_dir": "项目/Q3", "title": "Q3 分析"}
        )
    ).json()

    refs = (
        await client.post("/v1/workspace/refs", json={"paths": ["项目", "项目/Q3", "别的"]})
    ).json()
    assert [(r["id"], r["running"]) for r in refs["threads"]] == [(t["id"], False)]

    for src in ("项目/Q3", "项目"):
        resp = await client.post("/v1/workspace/move", json={"src": src, "dst": "改名了"})
        assert resp.status_code == 409, resp.text
        assert "Q3 分析" in resp.json()["message"]
    ok = await client.post(
        "/v1/workspace/move", json={"src": "项目/Q3/a.md", "dst": "项目/Q3/b.md"}
    )
    assert ok.status_code == 200
    assert (await client.post("/v1/workspace/delete", json={"paths": ["项目"]})).status_code == 204
    assert (await client.get(f"/v1/threads/{t['id']}")).status_code == 200


async def test_running_threads_dirs_cannot_be_deleted(client: httpx.AsyncClient) -> None:
    agent = await _agent(client)
    await client.put("/v1/workspace/files", params={"path": "Q3/a.md"}, content=b"a")
    t = (await client.post("/v1/threads", json={"agent_id": agent, "workspace_dir": "Q3"})).json()
    async with get_sessionmaker()() as session:
        thread = (
            await session.execute(select(Thread).where(Thread.thread_uuid == UUID(t["id"])))
        ).scalar_one()
        session.add(
            Run(thread_uuid=thread.thread_uuid, agent_version_uuid=uuid4(), status="running")
        )
        await session.commit()

    refs = (await client.post("/v1/workspace/refs", json={"paths": ["Q3"]})).json()
    assert refs["threads"][0]["running"] is True
    await client.put("/v1/workspace/files", params={"path": "别的.md"}, content=b"b")
    resp = await client.post("/v1/workspace/delete", json={"paths": ["别的.md", "Q3"]})
    assert resp.status_code == 409
    root = (await client.get("/v1/workspace/entries")).json()
    assert [f["name"] for f in root["files"]] == ["别的.md"]
    assert (
        await client.post("/v1/workspace/delete", json={"paths": ["Q3/a.md"]})
    ).status_code == 204


async def test_upload_limits_come_from_runtime_config(
    client: httpx.AsyncClient, limits: dict[str, int]
) -> None:
    limits["upload_max"] = 4
    too_big = await client.put("/v1/workspace/files", params={"path": "a.bin"}, content=b"12345")
    assert too_big.status_code == 413

    limits.update(upload_max=100, quota=6)
    assert (
        await client.put("/v1/workspace/files", params={"path": "a.bin"}, content=b"1234")
    ).status_code == 201
    over = await client.put("/v1/workspace/files", params={"path": "b.bin"}, content=b"123")
    assert over.status_code == 413 and "配额" in over.json()["message"]

    agent = await _agent(client)
    t = (await client.post("/v1/threads", json={"agent_id": agent, "workspace_dir": "对话"})).json()
    resp = await client.put(
        f"/v1/threads/{t['id']}/files", params={"path": "c.bin"}, content=b"123"
    )
    assert resp.status_code == 413
