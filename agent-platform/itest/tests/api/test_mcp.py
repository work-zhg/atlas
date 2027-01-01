from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from conftest import ADMIN, MEMBER, Lab

GW = "/mcp/api/v1"
GW_DB = "atlas_mcpgateway"


def service(lab: Lab, what: str, pass_identity: bool) -> tuple[str, str]:
    url = lab.config.tools_url
    body = {
        "kind": "rest",
        "connection": {"base_url": url, "spec_url": f"{url}/openapi.json"},
        "credential": {"type": "bearer", "secret": lab.config.tools_token},
        "name": lab.slug()[:24],
        "display_name": lab.named(what),
        "description": what,
        "visibility": "public",
        "pass_identity": pass_identity,
        "selected": ["GET /orders/{order_id}"],
    }
    made = lab.admin.post(f"{GW}/services", body)
    return made["name"], made["tools"][0]["name"]


def fresh_key(lab: Lab, who: str) -> str:
    api = lab.api(who)
    return api.post(f"{GW}/keys/{'me/reset' if api.get(f'{GW}/keys/me') else 'me'}")["secret"]


def through_mcp(
    lab: Lab, name: str, tool: str, secret: str, headers: dict[str, str]
) -> dict[str, Any]:
    response = httpx.post(
        f"{lab.config.base_url}/mcp/mcp/{name}",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {"order_id": f"O{lab.mark}"}},
        },
        headers={
            "Authorization": f"Bearer {secret}",
            "Accept": "application/json, text/event-stream",
            **headers,
        },
        timeout=60,
        trust_env=False,
    )
    assert response.status_code == 200, response.text
    said = response.json()
    assert "error" not in said, said
    return json.loads(said["result"]["content"][0]["text"])


@pytest.mark.case("MCP-A04")
def test_mcp_a04(lab: Lab) -> None:
    if not lab.config.tools_url:
        pytest.skip("没有假的外部服务")
    told, tool = service(lab, "认人的订单服务", True)
    blind, same = service(lab, "不认人的订单服务", False)
    secret = fresh_key(lab, MEMBER)
    forged = {"X-Uid": lab[ADMIN].id, "X-Auth-Uid": lab[ADMIN].id}
    order = through_mcp(lab, told, tool, secret, forged)
    assert (order["id"], order["caller"]) == (f"O{lab.mark}", str(lab[MEMBER].id))
    assert through_mcp(lab, blind, same, secret, forged)["caller"] == ""
    kept = lab.rows(
        "SELECT client_uid::text AS holder FROM mcp_api_key"
        " WHERE key_type = 'user' AND client_uid = %(u)s",
        GW_DB,
        u=lab[MEMBER].id,
    )
    assert kept == [{"holder": str(lab[MEMBER].id)}]
