from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import ADMIN, MCP, MEMBER, Lab, Outside

GW_DB = "atlas_mcpgateway"
INSIDE = (
    "127.0.0.1:8080",
    "atlas-agent.default.svc.cluster.local:8080",
    "10.96.0.1",
    "169.254.169.254",
    "localtest.me",
)


def orders(outside: Outside, what: str, pass_identity: bool) -> tuple[str, str]:
    made = outside.draft(what, "/openapi.json", "rest", pass_identity=pass_identity)
    outside.enable(made["name"])
    (reading,) = [t["name"] for t in made["tools"] if t["effect"] == "read"]
    return made["name"], reading


def fresh_key(lab: Lab, who: str) -> str:
    api = lab.api(who)
    return api.post(f"{MCP}/keys/{'me/reset' if api.get(f'{MCP}/keys/me') else 'me'}")["secret"]


def order_through(
    outside: Outside, name: str, tool: str, secret: str, headers: dict[str, str]
) -> dict[str, Any]:
    params = {"name": tool, "arguments": {"order_id": f"O{outside.lab.mark}"}}
    response = outside.rpc(name, secret, "tools/call", params, **headers)
    assert response.status_code == 200, response.text
    said = response.json()
    assert "error" not in said, said
    return json.loads(said["result"]["content"][0]["text"])


HELLO = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "itest", "version": "1"},
}


@pytest.mark.case("MCP-A01")
def test_mcp_a01(lab: Lab, outside: Outside) -> None:
    name = outside.service("客户系统")
    who = lab.person("用外部程序的人", {"atlas": "ATLAS_MEMBER"})
    secret, customer = fresh_key(lab, who), f"云帆{lab.mark}"
    hello = outside.rpc(name, secret, "initialize", HELLO)
    assert hello.status_code == 200, hello.text
    assert hello.json()["result"]["protocolVersion"]
    listed = outside.rpc(name, secret, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in listed} == {"query", "order", "broken"}
    asked = {"name": "query", "arguments": {"name": customer}}
    said = outside.rpc(name, secret, "tools/call", asked).json()["result"]
    assert f"客户「{customer}」的编号是 C-1024" in said["content"][0]["text"]

    made_up = f"{secret[:-6]}{'x' * 6}"
    for wrong in (made_up, "demo_made_up"):
        for method, params in (("initialize", HELLO), ("tools/list", None), ("tools/call", asked)):
            answer = outside.rpc(name, wrong, method, params)
            assert answer.status_code == 401, (method, answer.status_code)
            assert "query" not in answer.text

    lab.api(who).post(f"{MCP}/keys/me/block")
    assert outside.rpc(name, secret, "tools/list").status_code == 401
    kept = lab.rows(
        "SELECT status FROM mcp_api_key WHERE key_type = 'user' AND user_uuid = %(u)s",
        GW_DB,
        u=lab[who].id,
    )
    assert kept == [{"status": "blocked"}]


@pytest.mark.case("MCP-A02")
def test_mcp_a02(lab: Lab, outside: Outside) -> None:
    name = outside.service("客户系统")
    services = f"{MCP}/services"
    for where in INSIDE:
        body = {"kind": "mcp", "address": f"http://{where}/mcp"}
        assert lab.admin.refusal("POST", services, body) == (400, "CONNECT_FAILED"), where
        sheet = {"kind": "rest", "address": f"{outside.url}/openapi.json"}
        base = {"base_url": f"http://{where}", "credential": {"type": "none"}}
        assert lab.admin.refusal("POST", services, sheet | base) == (400, "CONNECT_FAILED"), where
        moved = lab.admin.refusal(
            "PUT", f"{services}/{name}/connection", {"address": body["address"]}
        )
        assert moved == (400, "CONNECT_FAILED"), where
    kept = lab.rows(
        "SELECT name, connection::text AS connection FROM mcp_service WHERE tenant_uuid = %(t)s",
        GW_DB,
        t=lab.company.id,
    )
    assert [k["name"] for k in kept if any(where in k["connection"] for where in INSIDE)] == []


@pytest.mark.case("MCP-A04")
def test_mcp_a04(lab: Lab, outside: Outside) -> None:
    told, tool = orders(outside, "认人的订单服务", True)
    blind, same = orders(outside, "不认人的订单服务", False)
    secret = fresh_key(lab, MEMBER)
    forged = {"X-Uid": lab[ADMIN].id, "X-Auth-Uid": lab[ADMIN].id}
    order = order_through(outside, told, tool, secret, forged)
    assert (order["id"], order["caller"]) == (f"O{lab.mark}", str(lab[MEMBER].id))
    assert order_through(outside, blind, same, secret, forged)["caller"] == ""
    kept = lab.rows(
        "SELECT user_uuid::text AS holder FROM mcp_api_key"
        " WHERE key_type = 'user' AND user_uuid = %(u)s",
        GW_DB,
        u=lab[MEMBER].id,
    )
    assert kept == [{"holder": str(lab[MEMBER].id)}]


@pytest.mark.case("MCP-A05")
def test_mcp_a05(lab: Lab, outside: Outside) -> None:
    name, draft = outside.service("客户系统"), outside.draft("没启用的")["name"]
    member, service = lab.api(MEMBER), f"{MCP}/services/{name}"
    secret = {"type": "bearer", "secret": "demo_someone_else"}
    for method, path, body in (
        ("POST", f"{MCP}/services", {"kind": "mcp", "address": f"{outside.url}/mcp"}),
        ("PATCH", service, {"display_name": "改掉"}),
        ("PUT", f"{service}/credential", secret),
        ("PUT", f"{service}/scope", {"everyone": False}),
        ("POST", f"{service}/disable", None),
        ("POST", f"{service}/tools/query/call", {"arguments": {"name": "一"}}),
    ):
        assert member.refusal(method, path, body)[0] == 403, (method, path)
    seen = member.get(service)
    assert {t["name"] for t in seen["tools"]} == {"query", "order", "broken"}
    assert seen["manage"] is None
    assert outside.url not in str(seen)
    assert member.refusal("GET", f"{MCP}/services/{draft}")[0] == 404
    (kept,) = lab.rows(
        "SELECT status, visibility, updated_by FROM mcp_service WHERE name = %(n)s", GW_DB, n=name
    )
    assert (kept["status"], kept["visibility"]) == ("enabled", "public")
    assert kept["updated_by"] == lab[ADMIN].id
