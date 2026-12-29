from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_redis import RedisConfig, RedisRuntime
from atlas_tenancy import TenantScope
from fakes import TENANT, FakeHost, FakeUserCenter, MemoryStore, Person
from fastapi import FastAPI

TEST_DB = "atlas_wiki_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"
REDIS_URL = "redis://unit-test.invalid:6379/14"
REDIS_SERVICE = "wiki-test"
OPS_KEY = "ops-test-key"


@pytest.fixture(scope="session", autouse=True)
def _settings() -> Iterator[None]:
    overrides = {
        "ATLAS_WIKI_DATABASE_URL": TEST_URL,
        "ATLAS_WIKI_REDIS_URL": REDIS_URL,
        "ATLAS_WIKI_REDIS_SERVICE": REDIS_SERVICE,
        "ATLAS_WIKI_OPS_API_KEY": OPS_KEY,
    }
    from atlas_wiki.settings import get_settings

    with pytest.MonkeyPatch.context() as patch:
        for name, value in overrides.items():
            patch.setenv(name, value)
        get_settings.cache_clear()
        settings = get_settings()
        settings.uc_base_url = "http://uc"
        settings.converter_url = "http://converter"
        yield
    get_settings.cache_clear()
    assert os.environ.get("ATLAS_WIKI_DATABASE_URL") != TEST_URL


@pytest.fixture(autouse=True)
async def _database() -> AsyncIterator[None]:
    from atlas_wiki.db.session import get_engine, get_sessionmaker

    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    yield
    await get_engine().dispose()


@dataclass
class FakeConverter:
    asked: int = 0
    status: int = 200
    down: bool = False

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked += 1
        if self.down:
            raise httpx.ConnectError("连不上", request=request)
        assert request.url.path == "/forms/libreoffice/convert"
        return httpx.Response(self.status, content=b"%PDF-1.7 converted")


@dataclass
class Env:
    app: FastAPI
    http: httpx.AsyncClient
    uc: FakeUserCenter
    host: FakeHost
    store: MemoryStore
    converter: FakeConverter
    lin: Person
    wang: Person
    zhao: Person
    made: dict[str, UUID] = field(default_factory=dict)

    @property
    def wiki(self) -> Any:
        return self.app.state.wiki

    async def call(self, who: Person, method: str, path: str, expect: int = 200, **kw: Any) -> Any:
        headers = {
            "X-Uid": who.uid,
            "X-Tenant-Id": str(who.tenant),
            "Accept-Language": who.locale,
        }
        r = await self.http.request(method, f"/v1{path}", headers=headers, **kw)
        assert r.status_code == expect, f"{method} {path} → {r.status_code} {r.text[:500]}"
        if r.headers.get("content-type", "").startswith("application/json"):
            return r.json()
        return r

    async def settle(self) -> None:
        await self.wiki.background.settle()

    async def project(
        self,
        name: str = "订单后台",
        files: dict[str, bytes] | None = None,
        *,
        who: Person | None = None,
        visibility: str = "public",
    ) -> UUID:
        body = {"name": name, "description": f"{name}的资料", "visibility": visibility}
        made = await self.call(who or self.lin, "POST", "/projects", 202, json=body)
        await self.settle()
        project = UUID(made["id"])
        if files:
            await self.push(project, files, who=who)
        return project

    async def push(
        self, project: UUID, files: dict[str, bytes | None], *, who: Person | None = None, **kw: Any
    ) -> str:
        commit = self.host.push(project, files, **kw)
        r = await self.http.post(
            "/internal/v1/pushes",
            json={"key": str(project), "commit": commit},
            headers={
                "X-Caller-App": "coderepo",
                "X-Tenant-Id": str((who or self.lin).tenant),
            },
        )
        assert r.status_code == 204, r.text
        await self.settle()
        return commit

    async def tree(self, project: UUID, who: Person | None = None) -> dict[str, Any]:
        return await self.call(who or self.lin, "GET", f"/projects/{project}/tree")

    async def blob(self, project: UUID, path: str) -> str:
        files = (await self.tree(project))["files"]
        return next(f["blob_id"] for f in files if f["path"] == path)

    async def stage(self, name: str, data: bytes, who: Person | None = None) -> str:
        made = await self.call(
            who or self.lin, "PUT", "/uploads", 201, params={"name": name}, content=data
        )
        return made["id"]


@pytest.fixture
async def env() -> AsyncIterator[Env]:
    from atlas_wiki.api.app import create_app
    from atlas_wiki.params import Limits
    from atlas_wiki.settings import get_settings
    from atlas_wiki.wiring import Wiki

    uc, host, store, converter = FakeUserCenter(), FakeHost(), MemoryStore(), FakeConverter()
    lin = uc.add("林晓", "linxiao", uid="00000000-0000-7000-8000-0000000000a1")
    wang = uc.add("王磊", "wanglei", uid="00000000-0000-7000-8000-0000000000b2")
    zhao = uc.add("赵工", "zhao", can_create=False, uid="00000000-0000-7000-8000-0000000000c3")
    settings = get_settings()
    rt = RedisRuntime(RedisConfig(url=REDIS_URL, service=REDIS_SERVICE))
    wiki = Wiki.build(
        settings,
        uc_transport=httpx.ASGITransport(app=uc.app()),
        converter_transport=httpx.MockTransport(converter),
        host=host,
        store=store,
        redis=rt.commands,
        limits=Limits(),
    )
    wiki.redis_rt = rt
    app = create_app(settings=settings, wiki=wiki)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://wiki"
    ) as http:
        try:
            yield Env(app, http, uc, host, store, converter, lin, wang, zhao)
        finally:
            await wiki.aclose()


@pytest.fixture
def in_tenant() -> Iterator[None]:
    with TenantScope.enter(TENANT):
        yield
