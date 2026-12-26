from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from fnmatch import fnmatchcase
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from atlas_agent.db.session import get_engine, get_sessionmaker
from atlas_agent.redisx import get_redis_component
from atlas_agent.settings import Settings, get_settings
from atlas_kmsclient import KmsClient, LocalKms
from atlas_tenancy import TenantScope

from tests.fake_model_platform import FakeModelPlatform
from tests.fake_uc import TEST_TENANT, FakeUC
from tests.gateway_env import gateway, gateway_environment, upstream  # noqa: F401
from tests.ops_env import ops_key  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[4]

_OBJECT_STORAGE_KEYS = (
    "OSS_ENDPOINT",
    "OSS_BUCKET",
    "OSS_ROOT",
    "OSS_ACCESS_KEY_ID",
    "OSS_ACCESS_KEY_SECRET",
    "OSS_ADDRESSING_STYLE",
    "OSS_REGION",
)


@pytest.fixture(scope="session", autouse=True)
def _seed() -> None:
    import asyncio

    import mock_pg

    from tests.db_seed import plant

    async def _plant() -> None:
        async with get_sessionmaker()() as session:
            await plant(session)
        await get_engine().dispose()

    mock_pg.reset()
    asyncio.run(_plant())
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    mock_pg.keep_as_seed()


@pytest.fixture(scope="session", autouse=True)
def _localhost_is_never_proxied() -> Iterator[None]:
    saved = {k: os.environ.get(k) for k in ("ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")}
    os.environ["ALL_PROXY"] = "http://127.0.0.1:1"
    os.environ["all_proxy"] = "http://127.0.0.1:1"  # noqa: SIM112
    os.environ["NO_PROXY"] = "127.0.0.1,localhost,::1"
    os.environ["no_proxy"] = "127.0.0.1,localhost,::1"
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@pytest.fixture(scope="session", autouse=True)
def _object_storage_is_not_inherited_from_the_developer(tmp_path_factory) -> Iterator[None]:
    filtered = tmp_path_factory.mktemp("env") / "env-without-object-storage"
    source = REPO_ROOT / ".env"
    lines = source.read_text(encoding="utf-8").splitlines() if source.exists() else []
    filtered.write_text(
        "\n".join(
            line
            for line in lines
            if line.strip().split("=", 1)[0].strip().upper() not in _OBJECT_STORAGE_KEYS
        ),
        encoding="utf-8",
    )

    saved = {key: os.environ.pop(key, None) for key in _OBJECT_STORAGE_KEYS}
    Settings.model_config["env_file"] = filtered
    get_settings.cache_clear()
    try:
        yield
    finally:
        Settings.model_config["env_file"] = source
        for key, value in saved.items():
            if value is not None:
                os.environ[key] = value
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _in_test_tenant() -> Iterator[None]:
    with TenantScope.enter(UUID(TEST_TENANT)):
        yield


@pytest.fixture(autouse=True)
def fake_user_center(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeUC]:
    import httpx
    from atlas_agent.api import app as app_module
    from atlas_agent.auth.service import data_level_cache, snapshot_cache
    from atlas_agent.auth.uc import UCClient

    fake = FakeUC()
    monkeypatch.setattr(
        app_module,
        "UCClient",
        lambda settings: UCClient(settings, transport=httpx.MockTransport(fake.handler)),
    )
    snapshot_cache.clear()
    data_level_cache.clear()
    yield fake
    snapshot_cache.clear()
    data_level_cache.clear()


ACCOUNTS = yaml.safe_load(
    (REPO_ROOT / "deploy/local/config/accounts.yaml").read_text(encoding="utf-8")
)
REDIS_KEYS = ACCOUNTS["services"]["agent"]["redis"]["keys"]


@pytest.fixture(autouse=True)
def _redis_keys_are_granted() -> Iterator[None]:
    from unit_env import redis_keys

    yield
    denied = sorted(k for k in redis_keys() if not any(fnmatchcase(k, p) for p in REDIS_KEYS))
    assert not denied, f"accounts.yaml 没给 Agent 的 Redis 账号这些键的权限：{denied}"


LOCAL_KMS = LocalKms()


@pytest.fixture(autouse=True)
def local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
    from atlas_agent import kms

    client = KmsClient(LOCAL_KMS)
    monkeypatch.setattr(kms, "get_kms", lambda: client)
    return LOCAL_KMS


@pytest.fixture(autouse=True)
def fake_model_platform() -> Iterator[FakeModelPlatform]:
    import httpx
    from atlas_agent.providers.llm.model_platform import (
        ModelPlatformClient,
        reset_model_platform_cache,
    )
    from atlas_agent.services.service_models import reset_service_model_cache

    fake = FakeModelPlatform()
    reset_model_platform_cache()
    reset_service_model_cache()
    ModelPlatformClient.transport = httpx.MockTransport(fake.handle)
    yield fake
    ModelPlatformClient.transport = None
    reset_model_platform_cache()
    reset_service_model_cache()


@pytest.fixture(autouse=True)
async def _reset_db_singletons() -> AsyncIterator[None]:
    yield
    engine = get_engine()
    await engine.dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    await get_redis_component().aclose()
    get_redis_component.cache_clear()
