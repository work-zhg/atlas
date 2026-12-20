"""MCP 网关测试的夹具。

★ 独立测试库 atlas_mcpgateway_test，不碰开发库。
★ 用户中心是替身：数据权限、Key 的主体用内存实现（FakePermissions），
  授权快照用 httpx.MockTransport。
★ 上游是替身（fake_upstreams.py）：MCP、REST 在后台线程里起 uvicorn，gRPC 起 grpc 服务；
  网关经真实的网络调它们。
★ 网关本身经 ASGITransport 跑在测试的 event loop 里（库连接绑定 event loop）。
★ Trace 用内存导出器：断言 Span 和网关加的属性。
★ KMS 是客户端库的 LocalKms（进程内）：不连 KMS，也不会读到 .env 里的真地址。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from fake_upstreams import FakeGrpc, FakeMcp, FakeRest, http_upstreams, serve_in_thread
from gateway_testkit import OPS_KEY, TEST_TENANT, USERS_ELSEWHERE, FakePermissions
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

#: 进程内的 KMS：材料全程共用，明文缓存每个 KmsClient 一份
LOCAL_KMS = LocalKms()

TEST_DB = "atlas_mcpgateway_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"
_TABLES = (
    "mcp_service",
    "mcp_tool",
    "mcp_api_key",
    "mcp_audit",
    "mcp_data_object",
    "mcp_platform_service",
    "mcp_platform_tool",
)

# 本机的服务不走代理：开着 HTTP(S)_PROXY 时，httpx2（FastMCP）会把发往 127.0.0.1 的请求也送进代理
os.environ["NO_PROXY"] = os.environ["no_proxy"] = ",".join(
    filter(None, [os.environ.get("NO_PROXY"), "127.0.0.1", "localhost", "gateway"])
)
os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)

_MCP = FakeMcp()
_REST = FakeRest()
_GRPC = FakeGrpc()
_SPANS: Any = None


def _tracing() -> Any:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@pytest.fixture(scope="session", autouse=True)
def _environment() -> Iterator[str]:
    global _SPANS
    from atlas_mcpgateway.settings import get_settings

    _SPANS = _tracing()
    _GRPC.start()
    with serve_in_thread(http_upstreams(_MCP, _REST)) as base:
        overrides = {
            "ATLAS_MCPGW_DATABASE_URL": TEST_URL,
            # 上游替身都在本机：放开回环（默认不许连内部地址，见 upstream/guard.py）
            "ATLAS_MCPGW_UPSTREAM_ALLOW_CIDRS": '["127.0.0.0/8", "::1/128"]',
            "ATLAS_MCPGW_OPS_API_KEY": OPS_KEY,
        }
        saved = {k: os.environ.get(k) for k in overrides}
        os.environ.update(overrides)
        get_settings.cache_clear()
        # 系统参数（settings.py 的 param 字段）不读环境变量：建好设置后直接写上
        settings = get_settings()
        settings.maintainer_tick_s = 0
        settings.uc_base_url = "http://uc.invalid"
        settings.perm_cache_ttl_s = 0
        # 真要连 KMS 就会失败：服务里的 KMS 一律由 _local_kms 换成 LocalKms
        settings.kms_url = "http://kms.invalid"
        settings.kms_rewrap_interval_s = 0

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
        from atlas_mcpgateway.__main__ import migrate

        migrate()
        asyncio.run(_test_params())
        try:
            yield base
        finally:
            _GRPC.stop()
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            get_settings.cache_clear()


async def _test_params() -> None:
    """系统参数（params.py）：立即刷新不限间隔、发现超时短一点。"""
    from atlas_mcpgateway.db.session import get_engine, get_sessionmaker
    from atlas_mcpgateway.params import DISCOVERY_TIMEOUT_S, MANUAL_REFRESH_MIN_S, gateway_config

    config = gateway_config()
    await config.register()
    for key, value in ((MANUAL_REFRESH_MIN_S, 0), (DISCOVERY_TIMEOUT_S, 5)):
        entry = await config.entry(key.name)
        if entry.effective != value:
            await config.set(key.name, value, expected_version=entry.item.version, by="test")
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture
def upstream_base(_environment: str) -> str:
    return _environment


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    from atlas_mcpgateway.db.session import get_engine, get_sessionmaker

    async with get_sessionmaker()() as session:
        await session.execute(text(f"TRUNCATE {', '.join(_TABLES)}"))
        await session.commit()
    yield
    # 引擎绑定 event loop；每个测试一个 loop，所以每个测试结束都要重建
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture(autouse=True)
def _local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
    """服务、命令行连的 KMS 都换成 LOCAL_KMS（每次连一个新 KmsClient：缓存不串）。"""
    from atlas_mcpgateway import __main__ as cli
    from atlas_mcpgateway import kms
    from atlas_mcpgateway.api import app as app_mod

    def connect(settings: Any) -> KmsClient:
        return KmsClient(LOCAL_KMS)

    for module in (kms, cli, app_mod):
        monkeypatch.setattr(module, "kms_client", connect)
    return LOCAL_KMS


@pytest.fixture
def fake_mcp() -> Iterator[FakeMcp]:
    _MCP.services.clear()
    yield _MCP
    _MCP.services.clear()


@pytest.fixture
def fake_rest() -> Iterator[FakeRest]:
    _REST.seen.clear()
    yield _REST


@pytest.fixture
def fake_grpc() -> Iterator[FakeGrpc]:
    _GRPC.seen.clear()
    yield _GRPC


@pytest.fixture
def spans() -> Any:
    _SPANS.clear()
    return _SPANS


@pytest.fixture
def perms() -> FakePermissions:
    return FakePermissions()


@pytest.fixture(autouse=True)
def _users_home() -> Iterator[None]:
    """授权快照由用户中心替身给（FakePermissions.authz）；每个测试后清掉「不在测试租户里的人」。"""
    yield
    USERS_ELSEWHERE.clear()


@pytest.fixture
async def app(perms: FakePermissions) -> AsyncIterator[Any]:
    from atlas_mcpgateway.api.app import create_app

    application = create_app(uc=perms)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://gateway",
        headers={"X-Tenant-Id": TEST_TENANT},
    ) as c:
        yield c
