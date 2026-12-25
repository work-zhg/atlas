from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from atlas_memory.db.session import get_engine, get_sessionmaker
from atlas_memory.settings import get_settings
from memory_testkit import BLOCKED_TENANTS, TEST_TENANT, USERS_ELSEWHERE, FakePermissions

TEST_DB = "atlas_memory_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"
OPS_KEY = "test-ops-key"


@pytest.fixture(scope="session", autouse=True)
def _test_database() -> Iterator[None]:
    saved = os.environ.get("ATLAS_MEMORY_DATABASE_URL")
    os.environ["ATLAS_MEMORY_DATABASE_URL"] = TEST_URL
    get_settings.cache_clear()

    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("ATLAS_MEMORY_DATABASE_URL", None)
        else:
            os.environ["ATLAS_MEMORY_DATABASE_URL"] = saved
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    yield
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture
def perms() -> FakePermissions:
    return FakePermissions()


@pytest.fixture
def fake_uc() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        uid = request.url.path.split("/")[-2]
        tenant = request.headers.get("x-tenant-id")
        home = USERS_ELSEWHERE.get(uid)
        if home is not None and home != tenant:
            return httpx.Response(404, json={"message": "用户不存在"})
        return httpx.Response(
            200,
            json={
                "can_access": tenant not in BLOCKED_TENANTS,
                "permissions": [],
                "user": {"id": uid, "status": "active", "tenant_id": tenant},
            },
        )

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _ops_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_MEMORY_OPS_API_KEY", OPS_KEY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
    USERS_ELSEWHERE.clear()
    BLOCKED_TENANTS.clear()


@pytest.fixture
async def client(
    perms: FakePermissions, fake_uc: httpx.MockTransport
) -> AsyncIterator[httpx.AsyncClient]:
    from atlas_memory.api.app import create_app

    app = create_app(perms=perms, uc_transport=fake_uc)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://memory",
        headers={"X-Tenant-Id": TEST_TENANT},
    ) as c:
        yield c
