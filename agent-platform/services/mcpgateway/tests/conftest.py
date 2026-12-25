from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from fake_upstreams import FakeGrpc, FakeMcp, FakeRest, http_upstreams, serve_in_thread
from gateway_testkit import OPS_KEY, TEST_TENANT, USERS_ELSEWHERE, FakePermissions

LOCAL_KMS = LocalKms()

TEST_DB = "atlas_mcpgateway_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"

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
            "ATLAS_MCPGW_UPSTREAM_ALLOW_CIDRS": '["127.0.0.0/8", "::1/128"]',
            "ATLAS_MCPGW_OPS_API_KEY": OPS_KEY,
        }
        saved = {k: os.environ.get(k) for k in overrides}
        os.environ.update(overrides)
        get_settings.cache_clear()
        settings = get_settings()
        settings.maintainer_tick_s = 0
        settings.uc_base_url = "http://uc.invalid"
        settings.perm_cache_ttl_s = 0
        settings.kms_url = "http://kms.invalid"
        settings.kms_rewrap_interval_s = 0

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
    from atlas_mcpgateway.params import DISCOVERY_TIMEOUT_S, MANUAL_REFRESH_MIN_S, gateway_config

    config = gateway_config()
    await config.register()
    for key, value in ((MANUAL_REFRESH_MIN_S, 0), (DISCOVERY_TIMEOUT_S, 5)):
        entry = await config.entry(key.name)
        if entry.effective != value:
            await config.set(key.name, value, expected_version=entry.item.version, by="test")


@pytest.fixture
def upstream_base(_environment: str) -> str:
    return _environment


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    from atlas_mcpgateway.db.session import get_engine, get_sessionmaker

    await _test_params()
    yield
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture(autouse=True)
def _local_kms(monkeypatch: pytest.MonkeyPatch) -> LocalKms:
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
