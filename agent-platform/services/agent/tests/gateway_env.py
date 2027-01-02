from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.providers.mcp import CallContext, KeyAuth, NativeMcpTools, SegmentSessions
from atlas_agent.providers.mcp import config as mcp_config
from atlas_agent.providers.mcp.gateway import (
    McpGatewayClient,
    agent_access,
    forget_access,
    gateway_catalog,
    reset_gateway_cache,
)
from atlas_engine.contracts.events import EventType
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcpgateway/tests"))
from fake_upstreams import (
    MCP_TOKEN,
    FakeMcp,
    FakeMcpService,
    ToolFailure,
    http_upstreams,
    serve_in_thread,
)
from gateway_testkit import (
    ADMIN,
    ROBOT,
    FakePermissions,
    add_service,
    as_user,
    mcp_at,
    revoke,
)
from gateway_testkit import agent_key as new_key
from gateway_testkit import grant as put_member

from tests.fake_uc import TEST_TENANT, TEST_USER

if TYPE_CHECKING:
    from atlas_mcpgateway.db.models import ApiKey
    from atlas_mcpgateway.keys.service import ApiKeys

__all__ = [
    "ADMIN",
    "AGENT",
    "ALICE",
    "GATEWAY",
    "GRANT_SECRET",
    "MCP_TOKEN",
    "ROBOT",
    "FakeMcp",
    "FakeMcpService",
    "FakePermissions",
    "ToolFailure",
    "agent_key",
    "as_user",
    "assemble",
    "call",
    "change_key",
    "ctx",
    "employee",
    "gateway",
    "gateway_environment",
    "grant",
    "key_of",
    "register",
    "register_platform",
    "text_of",
    "ungrant",
    "upstream",
]

GATEWAY_DB = "atlas_mcpgateway_test"
_GATEWAY_DB_URL = f"postgresql+asyncpg://unit-test.invalid/{GATEWAY_DB}"
GATEWAY = "http://gateway"
GRANT_SECRET = "demo_grant_secret"

ALICE = UUID("00000000-0000-7000-8000-0000000000a1")
AGENT = UUID("00000000-0000-7000-8000-0000000a6e01")

_UPSTREAM = FakeMcp()
_BASE: dict[str, str] = {}


@pytest.fixture(scope="module")
def gateway_environment() -> Iterator[str]:
    from atlas_mcpgateway.settings import get_settings as gateway_settings
    from fake_upstreams import FakeRest

    with serve_in_thread(http_upstreams(_UPSTREAM, FakeRest())) as base:
        _BASE["url"] = base
        overrides = {
            "ATLAS_MCPGW_DATABASE_URL": _GATEWAY_DB_URL,
            "ATLAS_MCPGW_MAINTAINER_TICK_S": "0",
            "ATLAS_MCPGW_MANUAL_REFRESH_MIN_INTERVAL_S": "0",
            "ATLAS_MCPGW_UC_BASE_URL": "http://uc.invalid",
            "ATLAS_MCPGW_PERM_CACHE_TTL_S": "0",
            "ATLAS_MCPGW_IDENTITY_GRANT_SECRET": GRANT_SECRET,
            "ATLAS_MCPGW_UPSTREAM_ALLOW_CIDRS": '["127.0.0.0/8", "::1/128"]',
        }
        saved = {k: os.environ.get(k) for k in overrides}
        os.environ.update(overrides)
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = ",".join(
            filter(None, [os.environ.get("NO_PROXY"), "127.0.0.1", "localhost", "gateway"])
        )
        gateway_settings.cache_clear()

        try:
            yield base
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            gateway_settings.cache_clear()


@pytest.fixture
def upstream() -> Iterator[FakeMcp]:
    _UPSTREAM.services.clear()
    yield _UPSTREAM
    _UPSTREAM.services.clear()


@pytest.fixture
async def gateway(
    monkeypatch: pytest.MonkeyPatch, upstream: FakeMcp
) -> AsyncIterator[tuple[Any, FakePermissions, httpx.AsyncClient]]:
    import httpx2
    from atlas_kmsclient import KmsClient
    from atlas_mcpgateway.api import app as gateway_app
    from atlas_mcpgateway.api.app import create_app
    from atlas_mcpgateway.db.session import get_engine, get_sessionmaker

    from tests.conftest import LOCAL_KMS

    monkeypatch.setattr(gateway_app, "kms_client", lambda settings: KmsClient(LOCAL_KMS))

    perms = FakePermissions()
    perms.accounts[TEST_USER] = {**perms.accounts[ADMIN], "id": TEST_USER, "account": "tester"}
    app = create_app(uc=perms)
    reset_gateway_cache()
    async with app.router.lifespan_context(app):
        monkeypatch.setattr(McpGatewayClient, "transport", httpx.ASGITransport(app=app))
        monkeypatch.setattr(mcp_config, "_transport", httpx2.ASGITransport(app=app))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=GATEWAY,
            headers={"X-Tenant-Id": TEST_TENANT},
        ) as client:
            yield app, perms, client
    reset_gateway_cache()
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


async def register(
    c: httpx.AsyncClient, name: str, *, everyone: bool = False, upstream: FakeMcp | None = None
) -> None:
    at = mcp_at(_BASE["url"], name)
    changes = {"display_name": name, "pass_identity": True}
    await add_service(c, at, name=name, everyone=everyone, **changes)
    if upstream is not None:
        upstream.services[name].seen.clear()


async def register_platform(name: str) -> None:
    from atlas_kmsclient import KmsClient
    from atlas_mcpgateway import wiring
    from atlas_mcpgateway.__main__ import add_service
    from atlas_mcpgateway.db.session import get_sessionmaker
    from atlas_mcpgateway.settings import get_settings
    from atlas_mcpgateway.upstream.gateway import UpstreamGateway
    from fake_upstreams import REST_KEY

    from tests.conftest import LOCAL_KMS

    def tool(tool_name: str, method: str, effect: str) -> dict[str, Any]:
        return {
            "name": tool_name,
            "description": tool_name,
            "effect": effect,
            "mapping": {
                "method": method,
                "path": "/customers/{id}" if method == "GET" else "/tickets",
                "params": [{"name": "id", "in": "path", "type": "string", "required": True}]
                if method == "GET"
                else [{"name": "title", "in": "body", "type": "string", "required": True}],
            },
        }

    spec = {
        "kind": "rest",
        "name": name,
        "display_name": name,
        "description": "平台登记的",
        "connection": {"base_url": f"{_BASE['url']}/rest/api", "spec_url": ""},
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "tools": [tool("get_form", "GET", "read"), tool("update_form", "POST", "write")],
    }
    upstream = UpstreamGateway(get_settings(), KmsClient(LOCAL_KMS))
    try:
        async with get_sessionmaker()() as s:
            catalog = wiring.catalog(s, FakePermissions(), upstream, platform=True)
            await add_service(catalog, spec, owner="ops-cli")
            await s.commit()
    finally:
        await upstream.aclose()


async def agent_key(c: httpx.AsyncClient, agent: UUID = AGENT) -> ApiKey:
    await new_key(c, str(agent), name="测试智能体")
    key = await key_of(agent)
    assert key is not None
    return key


async def key_of(agent: UUID) -> ApiKey | None:
    from atlas_mcpgateway.db.models import ApiKey
    from atlas_mcpgateway.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        return (
            await s.execute(select(ApiKey).where(ApiKey.client_code == str(agent)))
        ).scalar_one_or_none()


async def change_key(agent: UUID, how: Callable[[ApiKeys, ApiKey], Awaitable[Any]]) -> None:
    from atlas_kmsclient import KmsClient
    from atlas_mcpgateway import wiring
    from atlas_mcpgateway.access.key_access import AccessCache
    from atlas_mcpgateway.db.models import ApiKey
    from atlas_mcpgateway.db.session import get_sessionmaker

    from tests.conftest import LOCAL_KMS

    async with get_sessionmaker()() as s:
        uc = FakePermissions()
        keys = wiring.api_keys(s, uc, AccessCache(uc, 0), KmsClient(LOCAL_KMS))
        key = (await s.execute(select(ApiKey).where(ApiKey.client_code == str(agent)))).scalar_one()
        await how(keys, key)
        await s.commit()


async def grant(
    c: httpx.AsyncClient, service: str, key: ApiKey, tools: list[str] | None = None
) -> None:
    r = await put_member(c, service, str(key.client_code), tools, kind="agent")
    assert r.status_code == 200, r.text
    forget_access(str(key.client_code))


async def ungrant(c: httpx.AsyncClient, service: str, key: ApiKey) -> None:
    r = await revoke(c, service, str(key.client_code), kind="agent")
    assert r.status_code == 200, r.text
    forget_access(str(key.client_code))


def ctx(user: UUID = ALICE) -> CallContext:
    return CallContext(run_id=uuid4(), thread_id=uuid4(), user_id=user)


async def employee(_agent_id: UUID | str) -> UUID | None:
    return UUID(ROBOT)


async def assemble(
    tool_names: list[str],
    agent: UUID = AGENT,
    *,
    call_timeout_s: float = 30,
    max_result_chars: int = 100_000,
    digests: dict[str, str] | None = None,
    call_ctx: CallContext | None = None,
) -> tuple[list[Any], list[tuple[EventType, dict[str, Any]]], SegmentSessions]:
    catalog = await gateway_catalog(GATEWAY, ttl_s=0, redis=None)
    access = await agent_access(GATEWAY, agent, name="测试智能体", holder=employee, ttl_s=0)

    async def fetch() -> str | None:
        forget_access(agent)
        return (await agent_access(GATEWAY, agent, name="测试智能体", holder=employee, ttl_s=0)).key

    sessions = SegmentSessions(auth=KeyAuth(access.key) if access.key else None, fetch_key=fetch)
    notices: list[tuple[EventType, dict[str, Any]]] = []
    tools = await NativeMcpTools(
        catalog, call_timeout_s=call_timeout_s, max_result_chars=max_result_chars
    ).tools_for(
        tool_names,
        call_ctx or ctx(),
        digests=digests,
        reviews=catalog.reviews(),
        notices=notices,
        access=access,
        sessions=sessions,
    )
    return tools, notices, sessions


async def call(tools: list[Any], name: str, **args: Any) -> Any:
    from .fakes import invoke

    tool = next(t for t in tools if t.name == name)
    return await invoke(tool, **args)


def text_of(message: Any) -> str:
    content = message.content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return str(content)
