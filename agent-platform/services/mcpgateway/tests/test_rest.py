from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_mcpgateway.access.usercenter import DATA_SERVER
from atlas_tenancy import TenantScope
from fake_upstreams import REST_KEY, FakeRest
from gateway_testkit import (
    ADMIN,
    ALICE,
    BOB,
    CRM,
    TEST_TENANT,
    FakePermissions,
    add_service,
    apply_user_key,
    as_user,
    grant,
    mcp_client,
    rest_at,
    start_draft,
)
from mcp.shared.exceptions import MCPError

KEPT = (*CRM, "always_fail")


async def _create(client: httpx.AsyncClient, base: str, **over: Any) -> dict[str, Any]:
    return await add_service(client, rest_at(base), name="crm", keep=KEPT, **over)


async def test_every_operation_becomes_a_tool(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    r = await client.post("/api/v1/services", json=rest_at(upstream_base), headers=as_user(ALICE))
    assert r.status_code == 403
    draft = await start_draft(client, rest_at(upstream_base))
    assert draft["display_name"] == "CRM" and draft["skipped"] == ["POST /attachments"]
    tools = {t["name"]: t for t in draft["tools"]}
    assert {n: (t["effect"], t["status"]) for n, t in tools.items()} == {
        "get_customer": ("read", "active"),
        "search_customers": ("read", "active"),
        "create_ticket": ("write", "active"),
        "always_fail": ("read", "active"),
        "delete_customer": ("destructive", "disabled"),
    }
    ticket = tools["create_ticket"]["input_schema"]
    assert set(ticket["properties"]) == {"customer_id", "title", "priority"}
    assert set(ticket["required"]) == {"customer_id", "title"}
    assert tools["get_customer"]["mapping"]["path"] == "/customers/{id}"

    again = f"/api/v1/services/{draft['name']}/rediscover"
    found = (await client.post(again, json={}, headers=as_user(ADMIN))).json()["tools"]
    upload = next(t for t in found if t["key"] == "POST /attachments")
    assert "multipart/form-data" in upload["unsupported"]
    chosen = {"selected": ["POST /attachments"]}
    url = f"/api/v1/services/{draft['name']}/import"
    r = await client.post(url, json=chosen, headers=as_user(ADMIN))
    assert r.status_code == 400 and "不支持转换" in r.json()["message"]
    assert perms.objects == {}, "草稿不登记到用户中心"


async def test_enabling_registers_the_owner_and_hides_the_secret(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    body = await _create(client, upstream_base)
    assert (body["status"], body["everyone"]) == ("enabled", False)
    assert body["manage"]["credential"] == {
        "type": "apikey",
        "key": "X-Api-Key",
        "where": "header",
        "user": None,
        "token_url": None,
        "scope": None,
        "cert": None,
        "hint": f"••••{REST_KEY[-4:]}",
    }
    assert perms.owners_of(DATA_SERVER, "crm") == {ADMIN}


async def test_private_service_needs_grant_and_tool_level_grant_filters(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _create(client, upstream_base, pass_identity=True)
    key = await apply_user_key(client, ALICE)

    with pytest.raises(Exception) as denied:
        async with mcp_client(app, "crm", key["secret"]) as c:
            await c.list_tools()
    assert "没有权限使用" in str(denied.value)

    r = await grant(client, "crm", ALICE, ["get_customer", "search_customers"])
    assert r.status_code == 200, r.text

    audit = {"X-Uid": BOB, "X-Run-Id": "run-1", "X-Thread-Id": "thread-1", "X-Other": "x"}
    async with mcp_client(app, "crm", key["secret"], **audit) as c:
        names = {t.name for t in await c.list_tools()}
        assert names == {"get_customer", "search_customers"}
        result = await c.call_tool_mcp("get_customer", {"id": "C 1"})
        assert result.is_error is False
        assert result.structured_content == {"id": "C 1", "name": "云帆科技", "level": "B"}
        with pytest.raises(MCPError) as forbidden:
            await c.call_tool_mcp("create_ticket", {"customer_id": "C1", "title": "x"})
    assert forbidden.value.error.code == -32044
    assert forbidden.value.error.data["reason"] == "forbidden"
    assert forbidden.value.error.data["forwarded"] is False

    method, path, _query, headers, _body = fake_rest.seen[-1]
    assert (method, path) == ("GET", "/customers/C 1")
    assert headers["x-api-key"] == REST_KEY
    assert headers["x-auth-uid"] == ALICE
    assert headers["x-uid"] == ALICE
    assert (headers["x-run-id"], headers["x-thread-id"]) == ("run-1", "thread-1")
    assert "authorization" not in headers
    assert "x-other" not in headers


async def test_call_maps_query_body_pick_and_errors(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _create(client, upstream_base)
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "crm", ALICE)).status_code == 200
    r = await client.patch(
        "/api/v1/services/crm/tools/search_customers",
        json={"mapping": {"pick": "$.items"}},
        headers=as_user(ADMIN),
    )
    assert r.status_code == 200, r.text

    async with mcp_client(app, "crm", key["secret"]) as c:
        found = await c.call_tool_mcp("search_customers", {"q": "云帆", "limit": 5})
        assert found.content[0].text == '[{"id": "C1", "name": "云帆"}]'
        assert found.structured_content is None
        _m, _p, query, _h, _b = fake_rest.seen[-1]
        assert query == {"q": "云帆", "limit": "5"}

        ticket = await c.call_tool_mcp("create_ticket", {"customer_id": "C1", "title": "发票"})
        assert ticket.structured_content == {
            "ticket_id": "T-1",
            "customer_id": "C1",
            "title": "发票",
        }
        assert fake_rest.seen[-1][4] == {"customer_id": "C1", "title": "发票"}

        failed = await c.call_tool_mcp("always_fail", {})
        assert failed.is_error is True
        assert failed.content[0].text.startswith("HTTP 500")

        with pytest.raises(MCPError) as bad:
            await c.call_tool_mcp("create_ticket", {"title": "缺客户"})
    assert bad.value.error.code == -32602
    assert "customer_id" in bad.value.error.message


async def test_manual_tool_with_fixed_params(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    draft = await start_draft(client, rest_at(upstream_base, address=""))
    assert draft["tools"] == []
    name = draft["name"]
    tool = {
        "name": "top_customers",
        "description": "A 级客户",
        "effect": "read",
        "mapping": {
            "method": "GET",
            "path": "/customers",
            "params": [
                {"name": "q", "in": "query", "type": "string", "fixed": "A 级"},
                {"name": "limit", "in": "query", "type": "integer"},
            ],
        },
    }
    r = await client.post(f"/api/v1/services/{name}/tools", json=tool, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    assert set(r.json()["input_schema"]["properties"]) == {"limit"}

    bad = {**tool, "name": "bad", "mapping": {"method": "GET", "path": "/customers/{id}"}}
    r = await client.post(f"/api/v1/services/{name}/tools", json=bad, headers=as_user(ADMIN))
    assert r.status_code == 400
    assert "{id}" in r.json()["message"]

    everyone = {"everyone": True}
    await client.put(f"/api/v1/services/{name}/scope", json=everyone, headers=as_user(ADMIN))
    r = await client.post(f"/api/v1/services/{name}/enable", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    key = await apply_user_key(client, BOB)
    async with mcp_client(app, name, key["secret"]) as c:
        await c.call_tool_mcp("top_customers", {"limit": 3})
    assert fake_rest.seen[-1][2] == {"q": "A 级", "limit": "3"}


async def test_disabled_tool_and_bad_key(
    app: Any, client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _create(client, upstream_base, everyone=True)
    key = await apply_user_key(client, ALICE)
    off = {"tools": ["always_fail"], "active": False}
    r = await client.post("/api/v1/services/crm/tools/status", json=off, headers=as_user(ADMIN))
    assert [t["name"] for t in r.json()["tools"] if t["status"] == "disabled"] == [
        "always_fail",
        "delete_customer",
    ]
    async with mcp_client(app, "crm", key["secret"]) as c:
        assert "always_fail" not in {t.name for t in await c.list_tools()}
        with pytest.raises(MCPError) as unknown:
            await c.call_tool_mcp("always_fail", {})
    assert unknown.value.error.data["reason"] == "tool_unknown"

    r = await client.post(
        "/mcp/crm",
        json={"jsonrpc": "2.0", "id": 9, "method": "tools/list"},
        headers={
            "Authorization": "Bearer mk-nope",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert r.status_code == 401
    assert r.json() == {
        "jsonrpc": "2.0",
        "id": 9,
        "error": {
            "code": -32043,
            "message": "API Key 无效或已停用",
            "data": {"reason": "key_invalid", "forwarded": False, "service": "crm"},
        },
    }
    assert (await client.get("/mcp/crm")).status_code == 405


async def test_add_service_from_spec_file(
    app: Any,
    client: httpx.AsyncClient,
    perms: FakePermissions,
    fake_rest: FakeRest,
    upstream_base: str,
) -> None:
    from atlas_mcpgateway import wiring
    from atlas_mcpgateway.catalog import provision
    from atlas_mcpgateway.db.session import get_sessionmaker

    spec = {
        "kind": "rest",
        "name": "search",
        "display_name": "搜索",
        "pass_identity": False,
        "connection": {"base_url": f"{upstream_base}/rest/api", "spec_url": ""},
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "tools": [
            {
                "name": "find_customer",
                "description": "按关键词找客户",
                "mapping": {
                    "method": "GET",
                    "path": "/customers",
                    "params": [
                        {
                            "name": "query",
                            "in": "query",
                            "type": "string",
                            "required": True,
                            "field": "q",
                        },
                        {"name": "limit", "in": "query", "type": "string", "fixed": "5"},
                    ],
                    "pick": "$.items",
                },
            }
        ],
    }
    for expected in (True, False):
        with TenantScope.enter(UUID(TEST_TENANT)):
            async with get_sessionmaker()() as session:
                catalog = wiring.catalog(session, perms, app.state.upstream)
                row = await provision.add_service(catalog, spec, owner=ADMIN)
                await session.commit()
        assert (row is not None) is expected
    assert perms.owners_of(DATA_SERVER, "search") == {ADMIN}

    key = await apply_user_key(client, BOB)
    assert (await grant(client, "search", BOB)).status_code == 200
    async with mcp_client(app, "search", key["secret"]) as c:
        assert [t.name for t in await c.list_tools()] == ["find_customer"]
        await c.call_tool_mcp("find_customer", {"query": "云帆"})
    _method, path, query, headers, _body = fake_rest.seen[-1]
    assert (path, query) == ("/customers", {"q": "云帆", "limit": "5"})
    assert "x-auth-uid" not in headers
