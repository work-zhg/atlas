from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import mock_pg
import pytest
from atlas_mcpgateway.access.usercenter import DATA_SERVER
from atlas_mcpgateway.catalog.repository import ServiceRepository
from atlas_mcpgateway.catalog.service import ServiceCatalog
from fake_upstreams import (
    MCP_TOKEN,
    OPENAPI,
    REST_KEY,
    FakeGrpc,
    FakeMcp,
    jira,
)
from gateway_testkit import (
    ADMIN,
    ALICE,
    BOB,
    CAROL,
    FakePermissions,
    add_service,
    agent_key,
    apply_user_key,
    as_user,
    grant,
    mcp_at,
    mcp_client,
    members_of,
    rest_at,
    start_draft,
)

Client = httpx.AsyncClient


def _file(document: dict[str, Any]) -> str:
    return base64.b64encode(json.dumps(document).encode()).decode()


async def _refused(client: Client, where: dict[str, Any]) -> dict[str, Any]:
    r = await client.post("/api/v1/services", json=where, headers=as_user(ADMIN))
    assert r.status_code == 400, r.text
    assert r.json()["code"] == "CONNECT_FAILED" and mock_pg.rows("mcp_service") == []
    return {"message": r.json()["message"], **r.json()["details"]}


async def _ask(
    client: Client, method: str, path: str, body: Any = None, *, by: str = ADMIN
) -> httpx.Response:
    return await client.request(method, f"/api/v1/services/{path}", json=body, headers=as_user(by))


async def test_why_an_mcp_address_cannot_be_connected(
    client: Client, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    jira(fake_mcp)
    asked = await _refused(client, mcp_at(upstream_base, credential=None))
    assert (asked["problem"], asked["message"]) == ("login_required", "服务需要访问凭据")
    assert asked["auth"] == {"type": "bearer", "key": None, "where": None, "token_url": None}

    wrong = {"type": "bearer", "secret": "demo_wrong"}
    refused = await _refused(client, mcp_at(upstream_base, credential=wrong))
    assert (refused["problem"], refused["auth"]) == ("credential_rejected", None)
    assert "多余的空格" in refused["hint"]

    other = {**mcp_at(upstream_base), "address": f"{upstream_base}/rest/openapi.json"}
    assert (await _refused(client, other))["problem"] == "not_mcp"
    closed = {**mcp_at(upstream_base), "address": "http://127.0.0.1:1/mcp"}
    assert await _refused(client, closed) | {"hint": ""} == {
        "message": "连接不上 127.0.0.1",
        "problem": "unreachable",
        "hint": "",
        "auth": None,
    }


async def test_why_an_api_document_cannot_be_used(client: Client, upstream_base: str) -> None:
    page = {**rest_at(upstream_base), "address": f"{upstream_base}/mcp/nothing"}
    assert (await _refused(client, page))["problem"] == "not_api_document"
    bare = rest_at(upstream_base, address="", base_url="", file=_file(OPENAPI))
    missing = await _refused(client, bare)
    assert missing["problem"] == "base_url_missing" and "接口调用地址" in missing["hint"]

    scheme = {"type": "apiKey", "in": "header", "name": "X-Api-Key"}
    secured = {
        **OPENAPI,
        "servers": [{"url": f"{upstream_base}/rest/api"}],
        "security": [{"key": []}],
        "components": {**OPENAPI["components"], "securitySchemes": {"key": scheme}},
    }
    by_file = rest_at(upstream_base, address="", base_url="", file=_file(secured), credential=None)
    asked = await _refused(client, by_file)
    assert asked["problem"] == "login_required"
    assert asked["auth"] | {"token_url": 0} == {
        "type": "apikey",
        "key": "X-Api-Key",
        "where": "header",
        "token_url": 0,
    }
    credential = {**rest_at(upstream_base)["credential"]}
    draft = await start_draft(client, {**by_file, "credential": credential})
    assert draft["manage"]["connection"]["base_url"] == f"{upstream_base}/rest/api"


async def test_a_grpc_service_is_connected_by_address_alone(
    client: Client, fake_grpc: FakeGrpc
) -> None:
    where = {"kind": "grpc", "address": fake_grpc.address}
    draft = await start_draft(client, where)
    assert draft["name"] == "orderservice" and draft["manage"]["connection"]["tls"] == "plaintext"
    down = await _refused_grpc(client, {"kind": "grpc", "address": "127.0.0.1:1"})
    assert down["problem"] == "unreachable"
    bad = {**where, "file": base64.b64encode(b"not a descriptor").decode()}
    assert (await _refused_grpc(client, bad))["problem"] == "bad_descriptor"


async def _refused_grpc(client: Client, where: dict[str, Any]) -> dict[str, Any]:
    r = await client.post("/api/v1/services", json=where, headers=as_user(ADMIN))
    assert r.status_code == 400, r.text
    return dict(r.json()["details"])


async def test_a_draft_is_only_for_managers_until_it_is_enabled(
    app: Any,
    client: Client,
    perms: FakePermissions,
    fake_mcp: FakeMcp,
    upstream_base: str,
) -> None:
    jira(fake_mcp)
    name = (await start_draft(client, mcp_at(upstream_base)))["name"]
    assert name == "fake", "标识取自服务自己报的名字：地址是 IP"
    again = await start_draft(client, mcp_at(upstream_base))
    assert again["name"] == "fake-2"
    assert (await _ask(client, "DELETE", "fake-2")).json() == {"deleted": True}
    assert len(mock_pg.rows("mcp_tool")) == 3

    assert (await client.get("/api/v1/services", headers=as_user(ALICE))).json() == []
    for path in ("fake", "fake/scope"):
        assert (await _ask(client, "GET", path, by=ALICE)).status_code in (403, 404)
    assert (await client.get("/internal/metadata")).json() == {"services": []}
    key = await apply_user_key(client, ALICE)
    with pytest.raises(Exception, match="不存在"):
        async with mcp_client(app, "fake", key["secret"]) as c:
            await c.list_tools()

    r = await _ask(client, "PATCH", "fake", {"name": "jira", "display_name": "问题跟踪"})
    assert (r.json()["name"], r.json()["display_name"]) == ("jira", "问题跟踪")
    assert (await _ask(client, "POST", "jira/enable")).json()["message"] == "还没有设置可用范围"
    await agent_key(client, "agt_1")
    assert (await grant(client, "jira", ALICE, ["search_issues"])).status_code == 200
    assert (await grant(client, "jira", "agt_1")).status_code == 200
    assert mock_pg.rows("mcp_key_scope") == [], "启用以前不生效"
    every = ["search_issues", "create_issue"]
    off = {"tools": every, "active": False}
    await _ask(client, "POST", "jira/tools/status", off)
    assert (await _ask(client, "POST", "jira/enable")).json()["message"] == "至少启用一个工具"
    await _ask(client, "POST", "jira/tools/status", {**off, "active": True})

    enabled = (await _ask(client, "POST", "jira/enable")).json()
    assert (enabled["status"], enabled["everyone"], enabled["agents"]) == (
        "enabled",
        False,
        ["agt_1"],
    )
    assert await members_of(client, "jira") == {ALICE: ["search_issues"], "agt_1": None}
    assert perms.owners_of(DATA_SERVER, "jira") == {ADMIN}
    async with mcp_client(app, "jira", key["secret"]) as c:
        assert [t.name for t in await c.list_tools()] == ["search_issues"]

    r = await _ask(client, "PATCH", "jira", {"name": "other"})
    assert r.status_code == 409 and "启用以后不能修改" in r.json()["message"]
    assert (await _ask(client, "DELETE", "jira")).status_code == 409
    await _ask(client, "POST", "jira/disable")
    assert (await _ask(client, "POST", "jira/enable")).status_code == 200


async def test_two_managers_connecting_at_once_get_their_own_names(
    client: Client, fake_mcp: FakeMcp, upstream_base: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    jira(fake_mcp)
    first = await start_draft(client, mcp_at(upstream_base))
    look, late = ServiceRepository.named, [True]

    async def stale(self: ServiceRepository, names: Any, *, drafts: bool = False) -> Any:
        return {} if late and late.pop() else await look(self, names, drafts=drafts)

    monkeypatch.setattr(ServiceRepository, "named", stale)
    second = await start_draft(client, mcp_at(upstream_base))
    assert second["name"] == f"{first['name']}-2"
    assert [t["name"] for t in second["tools"]] == [t["name"] for t in first["tools"]]

    async def free(self: ServiceCatalog, name: str) -> None:
        return None

    monkeypatch.setattr(ServiceCatalog, "require_free", free)
    r = await _ask(client, "PATCH", second["name"], {"name": first["name"]})
    assert (r.status_code, r.json()["code"]) == (409, "SERVICE_EXISTS")


async def test_members_of_a_draft_can_be_changed_and_taken_away(
    client: Client, perms: FakePermissions, upstream_base: str
) -> None:
    name = (await start_draft(client, rest_at(upstream_base)))["name"]
    await grant(client, name, ALICE, ["get_customer"])
    await grant(client, name, BOB)
    await grant(client, name, ALICE)
    r = await client.delete(
        f"/api/v1/services/{name}/scope/members/person/{BOB}", headers=as_user(ADMIN)
    )
    assert r.json() == {
        "everyone": False,
        "members": [{"kind": "person", "id": ALICE, "name": "alice", "tools": None}],
        "owners": [],
        "can_edit": True,
    }
    assert mock_pg.rows("mcp_api_key") == []
    perms.accounts[ALICE]["status"] = "disabled"
    r = await _ask(client, "POST", f"{name}/enable")
    assert r.status_code == 400 and "「alice」的账号已停用" in r.json()["message"]


async def test_the_one_who_started_and_the_one_who_enabled_both_own_it(
    client: Client, perms: FakePermissions, upstream_base: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = (await start_draft(client, rest_at(upstream_base)))["name"]
    await _ask(client, "PUT", f"{name}/scope", {"everyone": True})
    authz = perms.authz

    async def both_manage(uid: str, tenant: Any) -> Any:
        return await authz(ADMIN if uid == CAROL else uid, tenant)

    monkeypatch.setattr(perms, "authz", both_manage)
    assert (await _ask(client, "POST", f"{name}/enable", by=CAROL)).status_code == 200
    assert perms.owners_of(DATA_SERVER, name) == {ADMIN, CAROL}


async def test_a_rejected_credential_marks_the_service_and_a_good_one_recovers_it(
    app: Any, client: Client, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira", everyone=True)
    key = await apply_user_key(client, ALICE)
    assert (await _ask(client, "POST", "jira/test")).status_code == 200

    svc.token = "demo_renewed"
    async with mcp_client(app, "jira", key["secret"]) as c:
        with pytest.raises(Exception, match="暂时不能使用"):
            await c.call_tool_mcp("search_issues", {"jql": "x"})
    seen = (await _ask(client, "GET", "jira", by=BOB)).json()
    assert seen["failing"]["problem"] == "credential_rejected"
    since = seen["failing"]["since"]
    r = await _ask(client, "POST", "jira/test")
    assert r.status_code == 400 and r.json()["details"]["problem"] == "credential_rejected"

    def credential(secret: str) -> dict[str, str]:
        return {"type": "bearer", "secret": secret}

    r = await _ask(client, "PUT", "jira/credential", credential("demo_wrong"))
    assert r.json()["details"]["problem"] == "credential_rejected"
    now = (await _ask(client, "GET", "jira")).json()
    assert now["failing"]["since"] == since
    assert now["manage"]["credential"]["hint"] == f"••••{MCP_TOKEN[-4:]}", "新的不对，旧的还在"

    fixed = (await _ask(client, "PUT", "jira/credential", credential("demo_renewed"))).json()
    assert fixed["failing"] is None and fixed["manage"]["credential"]["hint"] == "••••ewed"
    async with mcp_client(app, "jira", key["secret"]) as c:
        assert (await c.call_tool_mcp("search_issues", {"jql": "x"})).is_error is False


async def test_a_service_can_move_to_a_new_address(
    client: Client, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira")
    fake_mcp.services["jira2"] = fake_mcp.services["jira"]
    wrong = {"address": f"{upstream_base}/mcp/nothing"}
    r = await _ask(client, "PUT", "jira/connection", wrong)
    assert r.status_code == 400 and r.json()["details"]["problem"] == "not_mcp"
    right = {"address": f"{upstream_base}/mcp/jira2"}
    moved = (await _ask(client, "PUT", "jira/connection", right)).json()
    assert moved["manage"]["connection"]["url"] == f"{upstream_base}/mcp/jira2"
    assert moved["manage"]["credential"]["hint"] == f"••••{MCP_TOKEN[-4:]}"


async def test_only_managers_connect_and_change(client: Client, upstream_base: str) -> None:
    name = (await start_draft(client, rest_at(upstream_base)))["name"]
    for method, path, body in (
        ("POST", f"{name}/enable", None),
        ("POST", f"{name}/test", None),
        ("DELETE", name, None),
        ("PATCH", name, {"display_name": "x"}),
        ("PUT", f"{name}/credential", {"type": "none"}),
        ("POST", f"{name}/tools/get_customer/call", {"arguments": {"id": "C1"}}),
        ("PUT", f"{name}/scope", {"everyone": True}),
    ):
        r = await _ask(client, method, path, body, by=ALICE)
        assert r.status_code == 403, (method, path, r.text)
    assert (await _ask(client, "PATCH", name, {"display_name": " "})).status_code == 400
    bad = {"kind": "rest", "file": "不是 base64"}
    r = await client.post("/api/v1/services", json=bad, headers=as_user(ADMIN))
    assert r.status_code == 400 and "base64" in r.json()["message"]
    assert REST_KEY not in json.dumps(mock_pg.rows("mcp_service"), default=str)
