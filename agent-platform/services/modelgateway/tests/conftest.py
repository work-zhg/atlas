"""模型管理平台测试的夹具。

★ 独立测试库 atlas_modelgateway_test，不碰开发库。
★ 用户中心是替身：数据权限用内存实现（FakePermissions），授权快照用 httpx.MockTransport。
★ 供应商是替身（gw_testkit.FakeUpstream），经 httpx.MockTransport 在进程内应答，不起端口。
★ KMS 是客户端库的 LocalKms（进程内）：不连 KMS，也不会读到 .env 里的真地址。
★ 平台本身经 ASGITransport 跑在测试的 event loop 里（库连接绑定 event loop）。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from modelgw_testkit import ADMIN, TENANT, FakePermissions
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = "atlas_modelgateway_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"
_TABLES = (
    "gw_model",
    "gw_api_key",
    "gw_audit",
    "gw_account",
    "gw_route",
    "gw_model_call",
    "gw_market_model",
    "gw_market_adoption",
    "app_tenant_setup",
)
#: 旧列的主密钥（测试专用）：迁移到 KMS 之前的数据用它加密
SECRET_KEY = "x3Gq2b6P0W9cJmUoq6a7mMb7aT1x0sQhYc8yFv0J3nE="
#: 进程内的 KMS：材料全程共用（造数和服务解得开同一份密文），明文缓存每个 KmsClient 一份
LOCAL_KMS = LocalKms()
#: 测试用的系统参数（settings.py 的 param 字段不读环境变量）：建好设置后直接写上
TEST_PARAMS: dict[str, Any] = {
    "uc_base_url": "http://uc.invalid",
    # 测试里每次都看最新的：授权改了立刻算
    "perm_cache_ttl_s": 0.0,
    "account_check_interval_s": 0.0,
    "key_refresh_interval_s": 0.0,
    # 真要连 KMS 就会失败：服务里的 KMS 一律由 _local_kms 换成 LocalKms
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

    async def _ensure() -> None:
        engine = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
            )
            if not exists:
                await conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        await engine.dispose()

    asyncio.run(_ensure())
    from atlas_modelgateway.__main__ import migrate

    migrate()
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
async def _clean_tables() -> AsyncIterator[None]:
    from atlas_modelgateway.db.session import get_engine, get_sessionmaker

    async with get_sessionmaker()() as session:
        await session.execute(text(f"TRUNCATE {', '.join(_TABLES)}"))
        # 参数写法：内置的是迁移写进去的，留着；测试新建的删掉
        await session.execute(text("DELETE FROM gw_param_style WHERE NOT builtin"))
        await session.commit()
    yield
    # 引擎绑定 event loop；每个测试一个 loop，所以每个测试结束都要重建
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture(autouse=True)
def _local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
    """管理平台、网关、命令行连的 KMS 都换成 LOCAL_KMS（每次连一个新 KmsClient：缓存不串）。"""
    from atlas_modelgateway import kms

    monkeypatch.setattr(kms, "kms_client", lambda settings, *, caller: KmsClient(LOCAL_KMS))
    return LOCAL_KMS


@pytest.fixture
def perms() -> FakePermissions:
    return FakePermissions()


@pytest.fixture(autouse=True)
def _fake_authz(monkeypatch: pytest.MonkeyPatch) -> None:
    """管理接口的授权快照：ADMIN 有 model:manage，其他人没有。"""
    from atlas_modelgateway import auth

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

    monkeypatch.setattr(auth, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(auth, "_cache", auth._Cache())


@pytest.fixture
def upstream() -> Any:
    from gw_testkit import FakeUpstream

    return FakeUpstream()


@pytest.fixture
async def app(perms: FakePermissions, upstream: Any) -> AsyncIterator[Any]:
    from atlas_modelgateway.api.app import create_app

    application = create_app(perms=perms, probe_transport=upstream.transport())
    application.state.guard = _OpenGuard()
    async with application.router.lifespan_context(application):
        yield application


class _OpenGuard:
    """测试里供应商是替身（*.test 解析不了）：地址检查一律放行。"""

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
