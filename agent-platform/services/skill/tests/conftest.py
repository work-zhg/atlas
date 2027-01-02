from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from uuid import UUID

import pytest
from atlas_skill.db.session import get_engine, get_sessionmaker
from atlas_skill.settings import get_settings
from atlas_tenancy import TenantScope
from skill_testkit import OPS_KEY, TEST_TENANT, Desk, FakeModel

TEST_DB = "atlas_skill_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"


@pytest.fixture(scope="session", autouse=True)
def _test_database() -> Iterator[None]:
    overrides = {
        "ATLAS_SKILL_DATABASE_URL": TEST_URL,
        "ATLAS_SKILL_OPS_API_KEY": OPS_KEY,
        "TENANT_BACKFILL_UUID": TEST_TENANT,
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)
    get_settings.cache_clear()

    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _in_test_tenant() -> Iterator[None]:
    with TenantScope.enter(UUID(TEST_TENANT)):
        yield


BLOCKED_TENANTS: set[str] = set()

ANYONE = {
    "can_access": True,
    "permissions": ["skill:upload", "skill:review", "audit:view"],
}


@pytest.fixture
def uc() -> object:
    import httpx
    from atlas_skill.access.usercenter import UserCenterGateway

    def handler(request: httpx.Request) -> httpx.Response:
        tenant = request.headers.get("x-tenant-id")
        user = {"status": "active", "tenant_id": tenant}
        if tenant in BLOCKED_TENANTS:
            return httpx.Response(200, json={"can_access": False, "permissions": [], "user": user})
        return httpx.Response(200, json={**ANYONE, "user": user})

    return UserCenterGateway("http://uc.invalid", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    yield
    BLOCKED_TENANTS.clear()
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture
def storage() -> Iterator[object]:
    import boto3
    from atlas_skill.store.objects import S3SkillStorage
    from moto import mock_aws

    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="test-bucket")
        yield S3SkillStorage(client, "test-bucket")


@pytest.fixture
def settings():  # type: ignore[no-untyped-def]
    return get_settings()


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def desk(storage, settings, model) -> Desk:  # type: ignore[no-untyped-def]
    return Desk(storage, settings, model)
