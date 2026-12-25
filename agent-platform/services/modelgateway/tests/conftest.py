from __future__ import annotations

import importlib
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import mock_pg
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from modelgw_testkit import ADMIN, TENANT, FakePermissions

TEST_DB = "atlas_modelgateway_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"
SECRET_KEY = "x3Gq2b6P0W9cJmUoq6a7mMb7aT1x0sQhYc8yFv0J3nE="
LOCAL_KMS = LocalKms()
TEST_PARAMS: dict[str, Any] = {
    "uc_base_url": "http://uc.invalid",
    "perm_cache_ttl_s": 0.0,
    "account_check_interval_s": 0.0,
    "key_refresh_interval_s": 0.0,
    "kms_url": "http://kms.invalid",
    "kms_rewrap_interval_s": 0.0,
}


@pytest.fixture(scope="session", autouse=True)
def _environment() -> Iterator[None]:
    from atlas_modelgateway.settings import get_settings

    overrides = {
        "ATLAS_MODELGW_DATABASE_URL": TEST_URL,
        "ATLAS_MODELGW_SECRET_KEYS": SECRET_KEY,
        "ATLAS_MODELGW_REDIS_URL": "",
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)
    get_settings.cache_clear()
    for name, value in TEST_PARAMS.items():
        setattr(get_settings(), name, value)

    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


def _builtin_styles() -> list[tuple[Any, ...]]:
    module = importlib.import_module("atlas_modelgateway.migrations.versions.m0007_param_registry")
    return module._BUILTIN


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    from atlas_modelgateway.db.models import GwParamStyle
    from atlas_modelgateway.db.session import get_engine, get_sessionmaker

    mock_pg.on_sql("gw_call_partitions_ensure(", lambda _params: (["ensure"], [(None,)]))
    async with get_sessionmaker()() as session:
        session.add_all(
            GwParamStyle(
                code=code,
                name=name,
                description=description,
                base=base,
                templates=templates,
                builtin=True,
                created_by="migration",
                updated_by="migration",
            )
            for code, name, description, base, templates in _builtin_styles()
        )
        await session.commit()
    yield
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture(autouse=True)
def _local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
    from atlas_modelgateway import kms

    monkeypatch.setattr(kms, "kms_client", lambda settings, *, caller: KmsClient(LOCAL_KMS))
    return LOCAL_KMS


@pytest.fixture
def perms() -> FakePermissions:
    return FakePermissions()


@pytest.fixture
def fake_uc() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        uid = request.url.path.split("/")[-2]
        ops = ["model:manage"] if uid == ADMIN else []
        return httpx.Response(
            200,
            json={
                "can_access": True,
                "permissions": ops,
                "user": {
                    "status": "active",
                    "tenant_id": request.headers.get("x-tenant-id", TENANT),
                },
            },
        )

    return httpx.MockTransport(handler)


@pytest.fixture
def upstream() -> Any:
    from gw_testkit import FakeUpstream

    return FakeUpstream()


@pytest.fixture
async def app(
    perms: FakePermissions, upstream: Any, fake_uc: httpx.MockTransport
) -> AsyncIterator[Any]:
    from atlas_modelgateway.api.app import create_app

    application = create_app(
        perms=perms, probe_transport=upstream.transport(), uc_transport=fake_uc
    )
    application.state.guard = _OpenGuard()
    async with application.router.lifespan_context(application):
        yield application


class _OpenGuard:
    async def check(self, url: str) -> None:
        return None

    def validate_static(self, url: str) -> str | None:
        return None


@pytest.fixture
async def client(app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://platform"
    ) as c:
        yield c
