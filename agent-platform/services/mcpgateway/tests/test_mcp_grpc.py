from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
from atlas_mcpgateway.catalog import health
from fake_upstreams import GRPC_TOKEN, MCP_TOKEN, Dropped, FakeGrpc, FakeMcp, jira
from gateway_testkit import (
    ADMIN,
    ALICE,
    BOB,
    add_service,
    apply_user_key,
    as_user,
    grant,
    mcp_at,
    mcp_client,
    start_draft,
)
from mcp.shared.exceptions import MCPError
from opentelemetry import trace


async def test_every_tool_of_an_mcp_service_is_read_with_its_effect(
    client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    jira(fake_mcp)
    draft = await start_draft(client, mcp_at(upstream_base))
    tools = {t["name"]: (t["effect"], t["status"]) for t in draft["tools"]}
    assert tools == {
        "search_issues": ("read", "active"),
        "create_issue": ("write", "active"),
        "broken": ("destructive", "disabled"),
    }


async def test_mcp_proxy_call_injects_credential_identity_and_trace(
    app: Any, client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira", pass_identity=True)
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "jira", ALICE)).status_code == 200
    with trace.get_tracer("test").start_as_current_span("atlas run") as root:
        trace_id = format(root.get_span_context().trace_id, "032x")
        async with mcp_client(app, "jira", key["secret"]) as c:
            listed = await c.list_tools()
            assert {t.name for t in listed} == {"search_issues", "create_issue", "broken"}
            before = len(svc.seen)
            ok = await c.call_tool_mcp("search_issues", {"jql": "project = A"})
            assert ok.content[0].text == f"找到 1 个：project = A 主体={ALICE}"
            failed = await c.call_tool_mcp("create_issue", {})
            assert failed.is_error is True
            with pytest.raises(MCPError) as upstream:
                await c.call_tool_mcp("broken", {})
    methods = [m for m, _h, _p in svc.seen[before:]]
    assert "tools/list" not in methods
    assert methods[:3] == ["initialize", "notifications/initialized", "tools/call"]
    assert upstream.value.error.code == -32051
    assert upstream.value.error.data["reason"] == "upstream_error"
    assert upstream.value.error.data["forwarded"] is True

    headers, params = svc.calls()[0]
    assert headers["authorization"] == f"Bearer {MCP_TOKEN}"
    assert headers["x-auth-uid"] == ALICE
    assert headers["traceparent"].split("-")[1] == trace_id
    assert params["_meta"]["traceparent"].split("-")[1] == trace_id


async def test_a_call_that_broke_off_after_it_was_sent_says_so(
    app: Any, client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)

    def drop(_args: dict[str, Any], _headers: dict[str, str]) -> str:
        raise Dropped

    await add_service(client, mcp_at(upstream_base), name="jira")
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "jira", ALICE)).status_code == 200
    svc.handlers["create_issue"] = drop

    async def refused() -> Any:
        async with mcp_client(app, "jira", key["secret"]) as c:
            with pytest.raises(MCPError) as down:
                await c.call_tool_mcp("create_issue", {"summary": "x"})
        return down.value.error.data

    broke = await refused()
    assert (broke["reason"], broke["forwarded"]) == ("upstream_unavailable", True)
    svc.token = "another"
    turned_away = await refused()
    assert (turned_away["reason"], turned_away["forwarded"]) == ("upstream_unavailable", False)


async def test_mcp_refresh_picks_up_new_and_removed_tools(
    app: Any, client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira")
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "jira", ALICE)).status_code == 200

    svc.tool("add_comment", "评论", lambda a, _h: "ok", properties={"body": {"type": "string"}})
    del svc.tools["broken"]
    r = await client.post("/api/v1/services/jira/refresh", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    body = r.json()
    assert {t["name"] for t in body["tools"]} == {"search_issues", "create_issue", "add_comment"}
    assert body["removed_tools"] == ["broken"]
    async with mcp_client(app, "jira", key["secret"]) as c:
        assert "add_comment" in {t.name for t in await c.list_tools()}


async def test_mcp_tools_cannot_be_edited(
    client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira")
    r = await client.patch(
        "/api/v1/services/jira/tools/create_issue", json={"effect": "read"}, headers=as_user(ADMIN)
    )
    assert r.status_code == 400


def _grpc_at(address: str, **over: Any) -> dict[str, Any]:
    credential = {"type": "metadata", "key": "Authorization", "secret": GRPC_TOKEN}
    return {"kind": "grpc", "address": address, "credential": credential, **over}


async def test_grpc_reflection_lists_methods(
    client: httpx.AsyncClient, fake_grpc: FakeGrpc
) -> None:
    draft = await start_draft(client, _grpc_at(f"grpc://{fake_grpc.address}"))
    assert draft["manage"]["connection"] == {
        "address": fake_grpc.address,
        "discovery": "reflection",
        "services": ["demo.v1.OrderService"],
        "tls": "plaintext",
    }
    assert draft["skipped"] == ["demo.v1.OrderService/Chat"]
    tools = {t["name"]: t for t in draft["tools"]}
    assert {n: (t["effect"], t["status"]) for n, t in tools.items()} == {
        "get_order": ("read", "active"),
        "list_items": ("read", "active"),
        "delete_order": ("destructive", "disabled"),
    }
    schema = tools["get_order"]["input_schema"]
    assert schema == {"type": "object", "properties": {"order_id": {"type": "string"}}}

    again = f"/api/v1/services/{draft['name']}/rediscover"
    found = (await client.post(again, json={}, headers=as_user(ADMIN))).json()
    assert found["services"] == ["demo.v1.OrderService"]
    methods = {t["key"].partition("/")[2]: t for t in found["tools"]}
    assert methods["ListItems"]["stream"] == "server" and methods["ListItems"]["exists"] is True
    assert methods["Chat"]["unsupported"] == "双向流"


async def test_grpc_unary_stream_and_errors(
    app: Any, client: httpx.AsyncClient, fake_grpc: FakeGrpc
) -> None:
    await add_service(
        client, _grpc_at(fake_grpc.address), name="order", everyone=True, pass_identity=True
    )
    key = await apply_user_key(client, ALICE)
    async with mcp_client(app, "order", key["secret"]) as c:
        order = await c.call_tool_mcp("get_order", {"order_id": "O-1"})
        assert order.structured_content == {
            "order_id": "O-1",
            "status": "PAID",
            "amount": 1299,
            "tags": ["vip"],
        }
        items = await c.call_tool_mcp("list_items", {"order_id": "O-1"})
        assert [m["sku"] for m in items.structured_content["messages"]] == [
            "SKU-0",
            "SKU-1",
            "SKU-2",
        ]
        missing = await c.call_tool_mcp("delete_order", {"order_id": "O-9"})
        assert missing.is_error is True
        assert missing.content[0].text == "gRPC NOT_FOUND: order O-9 not found"
        with pytest.raises(MCPError) as bad:
            await c.call_tool_mcp("get_order", {"order_id": 5})
    assert bad.value.error.code == -32602

    name, metadata, request = fake_grpc.seen[0]
    assert name == "GetOrder" and request == {"order_id": "O-1"}
    assert metadata["authorization"] == GRPC_TOKEN
    assert metadata["x-auth-uid"] == ALICE
    assert metadata["x-uid"] == ALICE


async def test_grpc_upstream_down_is_unavailable_and_marked_after_three_times(
    app: Any,
    client: httpx.AsyncClient,
    fake_grpc: FakeGrpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health, "RECORD_EVERY_S", 0)
    file = base64.b64encode(fake_grpc.descriptor_set()).decode()
    await add_service(client, _grpc_at("127.0.0.1:1", file=file), name="order", everyone=True)
    key = await apply_user_key(client, ALICE)

    async def failing() -> Any:
        r = await client.get("/api/v1/services/order", headers=as_user(BOB))
        return r.json()["failing"]

    for since in (False, False, True):
        async with mcp_client(app, "order", key["secret"]) as c:
            with pytest.raises(MCPError) as down:
                await c.call_tool_mcp("get_order", {"order_id": "O-1"})
        assert down.value.error.code == -32050
        assert down.value.error.data["reason"] == "upstream_unavailable"
        assert down.value.error.data["forwarded"] is False
        assert (await failing() is not None) is since
    assert (await failing())["text"] == "连接不上服务"
