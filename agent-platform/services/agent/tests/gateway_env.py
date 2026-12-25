"""Atlas 测 MCP 用的环境：真实的 MCP 网关（进程内）+ 上游 MCP 服务的替身（后台线程）。

MCP 网关用真实现：atlas_mcpgateway 的 app 经 ASGITransport 跑在测试的 event loop 里（它自己的
内存库），用户中心换成内存替身；上游 MCP 服务是后台线程里的替身（只认
网关注入的上游凭据）。Atlas 的内部接口调用（McpGatewayClient）、MCP 客户端（FastMCP / httpx2）
都经 ASGITransport 连到网关。

用法（测试模块里）：

    from tests.gateway_env import gateway, gateway_environment, upstream  # noqa: F401（夹具）
    pytestmark = pytest.mark.usefixtures("gateway_environment")

★ 网关测试里的替身（fake_upstreams、gateway_testkit）同一份，不复制。
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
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

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcpgateway/tests"))
from fake_upstreams import (
    MCP_TOKEN,
    FakeMcp,
    FakeMcpService,
    ToolFailure,
    http_upstreams,
    serve_in_thread,
)
from gateway_testkit import ADMIN, ATLAS, FakePermissions, as_user

from tests.fake_uc import TEST_TENANT

__all__ = [
    "ADMIN",
    "AGENT",
    "ALICE",
    "GATEWAY",
    "GRANT_SECRET",
    "MCP_TOKEN",
    "FakeMcp",
    "FakeMcpService",
    "FakePermissions",
    "ToolFailure",
    "agent_key",
    "as_user",
    "assemble",
    "call",
    "ctx",
    "gateway",
    "gateway_environment",
    "grant",
    "register",
    "register_platform",
    "text_of",
    "upstream",
]

GATEWAY_DB = "atlas_mcpgateway_test"
_GATEWAY_DB_URL = f"postgresql+asyncpg://unit-test.invalid/{GATEWAY_DB}"
GATEWAY = "http://gateway"
#: Atlas 和网关共享的身份凭据密钥
GRANT_SECRET = "demo_grant_secret"

ALICE = UUID("00000000-0000-7000-8000-0000000000a1")
#: 测试里的智能体
AGENT = UUID("00000000-0000-7000-8000-0000000a6e01")

_UPSTREAM = FakeMcp()
_BASE: dict[str, str] = {}


@pytest.fixture(scope="module")
def gateway_environment() -> Iterator[str]:
    """起上游替身、准备网关的库与设置。→ 上游替身的地址。"""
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
            # 上游替身在本机：放开回环（网关默认不许连内部地址）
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
    """上游 MCP 服务的替身（每个测试清空）：服务由测试自己放进 upstream.services。"""
    _UPSTREAM.services.clear()
    yield _UPSTREAM
    _UPSTREAM.services.clear()


@pytest.fixture
async def gateway(
    monkeypatch: pytest.MonkeyPatch, upstream: FakeMcp
) -> AsyncIterator[tuple[Any, FakePermissions, httpx.AsyncClient]]:
    """进程内的 MCP 网关（空库）。→ (app, 用户中心替身, 管理接口的客户端)。"""
    import httpx2
    from atlas_kmsclient import KmsClient
    from atlas_mcpgateway.api import app as gateway_app
    from atlas_mcpgateway.api.app import create_app
    from atlas_mcpgateway.db.session import get_engine, get_sessionmaker

    from tests.conftest import LOCAL_KMS

    # 网关的上游凭据、智能体 Key 原文交 KMS：换成进程内的 LocalKms，不连 KMS
    monkeypatch.setattr(gateway_app, "kms_client", lambda settings: KmsClient(LOCAL_KMS))

    # 授权快照也由用户中心替身给：ADMIN 有 mcp:manage，人都在请求头写的租户里
    perms = FakePermissions()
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


# ───────────────────────────── 网关上的操作（管理接口、内部接口）


async def register(
    c: httpx.AsyncClient, name: str, *, visibility: str = "private", upstream: FakeMcp | None = None
) -> None:
    """把上游替身里的服务 name 登记成 MCP 代理。"""
    body = {
        "kind": "mcp",
        "name": name,
        "visibility": visibility,
        "connection": {"url": f"{_BASE['url']}/mcp/{name}", "transport": "streamable"},
        "credential": {"type": "bearer", "secret": MCP_TOKEN},
    }
    r = await c.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    if upstream is not None:
        # 登记时网关自己拉过一次工具定义：之后只看调用
        upstream.services[name].seen.clear()


async def register_platform(name: str) -> None:
    """运维命令行登记一个平台服务（全平台一份）：一个只读、一个会改东西的 REST 工具。"""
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
            catalog = wiring.catalog(s, get_settings(), FakePermissions(), upstream, platform=True)
            await add_service(catalog, spec, owner="ops-cli")
            await s.commit()
    finally:
        await upstream.aclose()


async def agent_key(c: httpx.AsyncClient, agent: UUID = AGENT) -> dict[str, Any]:
    """智能体的 Key（和 Atlas 建智能体时一样经内部接口申请）。→ 管理接口里的 Key。"""
    r = await c.post(
        "/internal/client-keys",
        json={
            "client_type": "Agent",
            "client_code": str(agent),
            "name": "测试智能体",
            "owner_uid": str(ALICE),
        },
        headers=ATLAS,
    )
    assert r.status_code == 200, r.text
    keys = (await c.get("/api/v1/keys", headers=as_user(ADMIN))).json()["data"]
    return dict(next(k for k in keys if k["client_code"] == str(agent)))


async def grant(
    c: httpx.AsyncClient,
    service: str,
    key: dict[str, Any],
    scope: str,
    tools: list[str] | None = None,
) -> None:
    r = await c.put(
        f"/api/v1/services/{service}/grants/{key['id']}",
        json={"scope": scope, "tools": tools or []},
        headers=as_user(ADMIN),
    )
    assert r.status_code == 200, r.text
    forget_access(key["client_code"])


# ───────────────────────────── Atlas 侧：装配、调用


def ctx(user: UUID = ALICE) -> CallContext:
    return CallContext(run_id=uuid4(), thread_id=uuid4(), user_id=user)


async def assemble(
    tool_names: list[str],
    agent: UUID = AGENT,
    *,
    call_timeout_s: float = 30,
    max_result_chars: int = 100_000,
    digests: dict[str, str] | None = None,
    call_ctx: CallContext | None = None,
) -> tuple[list[Any], list[tuple[EventType, dict[str, Any]]], SegmentSessions]:
    """和 McpToolset.tools 同一套：问网关这个智能体的 Key 能用什么
    → 读元数据造工具。"""
    catalog = await gateway_catalog(GATEWAY, ttl_s=0, redis=None)
    access = await agent_access(GATEWAY, agent, name="测试智能体", owner=ALICE, ttl_s=0)

    async def fetch() -> str | None:
        forget_access(agent)
        return (await agent_access(GATEWAY, agent, name="测试智能体", owner=ALICE, ttl_s=0)).key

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
