from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import boto3
import pytest
from atlas_agent.api.v1 import previews
from atlas_agent.deps import get_redis
from atlas_agent.providers.filesystem import Workspace, WorkspaceListing
from atlas_agent.services import preview as preview_mod
from atlas_agent.services.preview import PreviewTokens
from atlas_agent.settings import Settings, get_settings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from moto import mock_aws

BUCKET = "atlas-test"
USER = "u-test"
TOKEN = "tok-abcdefghijklmnop"


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value
        if ex is not None:
            self.ttl[key] = ex

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def expire(self, key: str, seconds: int) -> None:
        self.ttl[key] = seconds


def _settings(**kw) -> Settings:
    return Settings(oss_bucket=BUCKET, **kw)  # type: ignore[call-arg]


@pytest.fixture
async def sessions():
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        a = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id="t-a", workspace_dir="t-a")
        b = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id="t-b", workspace_dir="t-b")
        await a.awrite("index.html", "<script src='assets/app.js'></script>")
        await a.awrite("assets/app.js", "console.log('hi')")
        await a.awrite("docs/index.html", "<p>docs</p>")
        await a.awrite("notes.md", "# 标题\n" + "x" * 5000)
        await a.awrite("中文 名.txt", "你好")
        await a.awrite(".hidden/secret.txt", "hidden")
        await a.awrite("report.pdf", "%PDF-1.4")
        await b.awrite("secret.txt", "B-SECRET")
        yield a, b


@pytest.fixture
def client(sessions, monkeypatch):
    a, _ = sessions

    async def fake_resolve(self, token: str):
        return WorkspaceListing(a) if token == TOKEN else None

    monkeypatch.setattr(PreviewTokens, "resolve", fake_resolve)
    app = FastAPI()
    settings = _settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET"],
        allow_headers=["Range"],
    )
    app.include_router(previews.router, prefix="/v1")
    app.dependency_overrides[get_redis] = lambda: FakeRedis()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def _url(path: str, token: str = TOKEN) -> str:
    return f"/v1/previews/{token}/{path}"


def _assert_isolated(resp) -> None:
    csp = resp.headers["content-security-policy"]
    assert "sandbox allow-scripts" in csp
    assert "allow-same-origin" not in csp
    assert "frame-ancestors" in csp
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert resp.headers["x-content-type-options"] == "nosniff"


def test_serves_file_with_type(client) -> None:
    resp = client.get(_url("assets/app.js"))
    assert resp.status_code == 200
    assert resp.text == "console.log('hi')"
    assert resp.headers["content-type"].startswith("text/javascript")
    assert resp.headers["etag"]
    _assert_isolated(resp)


@pytest.mark.parametrize(("path", "body"), [("", "<script"), ("docs/", "<p>docs")])
def test_directory_serves_index(client, path, body) -> None:
    resp = client.get(_url(path))
    assert resp.status_code == 200
    assert resp.text.startswith(body)


def test_markdown_is_plain_text(client) -> None:
    resp = client.get(_url("notes.md"))
    assert resp.headers["content-type"] == "text/plain; charset=utf-8"


def test_unicode_path(client) -> None:
    resp = client.get(_url("%E4%B8%AD%E6%96%87%20%E5%90%8D.txt"))
    assert resp.status_code == 200
    assert resp.text == "你好"


def test_range_returns_206(client) -> None:
    resp = client.get(_url("notes.md"), headers={"Range": "bytes=0-9"})
    assert resp.status_code == 206
    assert resp.headers["content-range"].startswith("bytes 0-9/")
    assert len(resp.content) == 10
    _assert_isolated(resp)


def test_if_none_match_returns_304(client) -> None:
    etag = client.get(_url("assets/app.js")).headers["etag"]
    resp = client.get(_url("assets/app.js"), headers={"If-None-Match": etag})
    assert resp.status_code == 304
    _assert_isolated(resp)


def test_pdf_drops_sandbox_only(client) -> None:
    resp = client.get(_url("report.pdf"))
    assert "sandbox" not in resp.headers["content-security-policy"]
    assert resp.headers["x-content-type-options"] == "nosniff"


def test_expired_token_is_410(client) -> None:
    resp = client.get(_url("index.html", token="nope"))
    assert resp.status_code == 410
    _assert_isolated(resp)


def test_missing_file_is_404(client) -> None:
    resp = client.get(_url("nope.js"))
    assert resp.status_code == 404
    _assert_isolated(resp)


def test_hidden_segments_are_404(client) -> None:
    resp = client.get(_url(".hidden/secret.txt"))
    assert resp.status_code == 404
    _assert_isolated(resp)


@pytest.mark.parametrize(
    ("path", "reaches_route"),
    [
        ("../t-b/secret.txt", False),
        ("../../../u-test/files/t-b/secret.txt", False),
        ("..%2Ft-b%2Fsecret.txt", True),
        ("%2e%2e/t-b/secret.txt", True),
        ("%2e%2e%2f%2e%2e%2f%2e%2e%2fu-test%2ffiles%2ft-b%2fsecret.txt", True),
        ("/data/files/t-b/secret.txt", True),
        ("/workspace/../skills/x", True),
    ],
)
def test_path_escape_cannot_read_other_session(client, path, reaches_route) -> None:
    resp = client.get(_url(path))
    assert resp.status_code in (400, 404, 410)
    assert "B-SECRET" not in resp.text
    if reaches_route:
        _assert_isolated(resp)


def test_opaque_origin_gets_wildcard_cors(client) -> None:
    resp = client.get(_url("assets/app.js"), headers={"Origin": "null"})
    assert resp.headers["access-control-allow-origin"] == "*"


def test_platform_origin_can_read_content_range(client) -> None:
    resp = client.get(
        _url("notes.md"),
        headers={"Origin": "http://localhost:3000", "Range": "bytes=0-9"},
    )
    assert "Content-Range" in resp.headers["access-control-expose-headers"]


class _Repo:
    def __init__(self, thread) -> None:
        self.thread = thread

    async def get(self, thread_id):
        return (self.thread, None) if self.thread and thread_id == self.thread.thread_uuid else None


async def test_issue_and_resolve_token(monkeypatch) -> None:
    redis = FakeRedis()
    settings = _settings(preview_token_ttl_s=120)
    owner = uuid4()
    thread = SimpleNamespace(
        thread_uuid=uuid4(),
        created_by_uuid=owner,
        owner_uuid=owner,
        space_prefix=None,
        workspace_dir="Q3 分析/report",
    )
    service = PreviewTokens(redis, settings)  # type: ignore[arg-type]

    token, _ = await service.issue(_Repo(thread), thread.thread_uuid)  # type: ignore[arg-type]
    assert len(token) >= 40

    seen = {}

    def fake_make_workspace(_settings, owner, thread_id, workspace_dir, space=None):
        seen.update(owner=str(owner), thread_id=str(thread_id), ws=workspace_dir)
        return SimpleNamespace()

    monkeypatch.setattr(preview_mod, "make_workspace", fake_make_workspace)
    monkeypatch.setattr(preview_mod, "WorkspaceListing", lambda fs: "listing")
    redis.ttl.clear()

    assert await service.resolve(token) == "listing"
    assert seen == {
        "owner": str(thread.created_by_uuid),
        "thread_id": str(thread.thread_uuid),
        "ws": "Q3 分析/report",
    }
    assert redis.ttl == {f"atlas:preview:{token}": 120}
    assert await service.resolve("unknown") is None


async def test_files_token_is_rooted_at_the_whole_file_space(monkeypatch) -> None:
    redis = FakeRedis()
    service = PreviewTokens(redis, _settings())  # type: ignore[arg-type]
    owner = uuid4()
    token, _ = await service.issue_files(owner)
    seen = {}

    def fake_make_workspace(_settings, user, thread_id, workspace_dir, space=None):
        seen.update(owner=str(user), ws=workspace_dir)
        return SimpleNamespace()

    monkeypatch.setattr(preview_mod, "make_workspace", fake_make_workspace)
    monkeypatch.setattr(preview_mod, "WorkspaceListing", lambda fs: "listing")
    assert await service.resolve(token) == "listing"
    assert seen == {"owner": str(owner), "ws": ""}


async def test_tokens_from_the_old_layout_are_treated_as_expired() -> None:
    import json

    redis = FakeRedis()
    service = PreviewTokens(redis, _settings())  # type: ignore[arg-type]
    redis.data["atlas:preview:old"] = json.dumps(
        {"thread_id": str(uuid4()), "owner_id": str(uuid4()), "workspace_thread_id": None}
    )
    assert await service.resolve("old") is None


async def test_issue_unknown_thread_is_404() -> None:
    from atlas_agent.errors import NotFound

    service = PreviewTokens(FakeRedis(), _settings())  # type: ignore[arg-type]
    with pytest.raises(NotFound):
        await service.issue(_Repo(None), uuid4())  # type: ignore[arg-type]


def test_base_url_prefers_configured_origin() -> None:
    same = PreviewTokens(FakeRedis(), _settings())  # type: ignore[arg-type]
    assert same.base_url("t", request_base="http://api:8000/") == "http://api:8000/v1/previews/t/"
    split = PreviewTokens(  # type: ignore[arg-type]
        FakeRedis(), _settings(preview_base_url="https://preview.example.com/")
    )
    assert split.base_url("t", request_base="http://api:8000/") == (
        "https://preview.example.com/v1/previews/t/"
    )


def test_listing_includes_etag(sessions) -> None:
    a, _ = sessions
    files, _ = WorkspaceListing(a).list()
    assert all(f["etag"] for f in files)
