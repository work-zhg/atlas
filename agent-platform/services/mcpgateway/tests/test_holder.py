from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_mcpgateway.access.usercenter import UserCenterGateway
from fake_upstreams import REST_KEY
from gateway_testkit import (
    ADMIN,
    ALICE,
    ROBOT,
    TEST_TENANT,
    FakePermissions,
    agent_key,
    apply_user_key,
    as_user,
    grant,
)


async def _service(client: httpx.AsyncClient, base: str, name: str, visibility: str) -> None:
    body = {
        "kind": "rest",
        "name": name,
        "visibility": visibility,
        "connection": {"base_url": f"{base}/rest/api", "spec_url": f"{base}/rest/openapi.json"},
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "selected": ["GET /customers/{id}"],
    }
    r = await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text


async def _reason(client: httpx.AsyncClient, service: str, secret: str) -> tuple[int, str]:
    r = await client.post(
        f"/mcp/{service}",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={
            "Authorization": f"Bearer {secret}",
            "Accept": "application/json, text/event-stream",
            "X-Uid": ADMIN,
        },
    )
    body = r.json()
    if "result" in body:
        return r.status_code, "ok"
    return r.status_code, f"{body['error']['data']['reason']}：{body['error']['message']}"


@pytest.fixture
async def keys(client: httpx.AsyncClient, upstream_base: str) -> dict[str, dict[str, Any]]:
    await _service(client, upstream_base, "crm", "private")
    await _service(client, upstream_base, "open", "public")
    alice = await apply_user_key(client, ALICE)
    robot = await agent_key(client, "agt_1")
    for key_id in (alice["id"], robot["key_uid"]):
        assert (await grant(client, "crm", key_id, "all")).status_code == 200
    return {
        ALICE: {"id": alice["id"], "secret": alice["secret"]},
        ROBOT: {"id": robot["key_uid"], "secret": robot["key"]},
    }


@pytest.mark.parametrize("holder", [ALICE, ROBOT])
async def test_a_key_follows_the_account_it_belongs_to(
    client: httpx.AsyncClient,
    perms: FakePermissions,
    keys: dict[str, dict[str, Any]],
    holder: str,
) -> None:
    secret = keys[holder]["secret"]

    async def both() -> set[tuple[int, str]]:
        return {await _reason(client, s, secret) for s in ("crm", "open")}

    assert await both() == {(200, "ok")}
    perms.accounts[holder]["status"] = "disabled"
    [(status, said)] = await both()
    assert status == 403 and said.startswith("holder_inactive：") and "已停用" in said
    listed = (await client.get("/api/v1/keys", headers=as_user(ADMIN))).json()["data"]
    assert {k["id"]: (k["status"], k["holder_active"]) for k in listed} == {
        keys[h]["id"]: ("active", h != holder) for h in (ALICE, ROBOT)
    }
    perms.accounts[holder]["status"] = "active"
    assert await both() == {(200, "ok")}


async def test_all_keys_of_a_suspended_company_stop(
    client: httpx.AsyncClient, perms: FakePermissions, keys: dict[str, dict[str, Any]]
) -> None:
    perms.companies_off.add(TEST_TENANT)
    for key in keys.values():
        for service in ("crm", "open"):
            status, said = await _reason(client, service, key["secret"])
            assert status == 403 and said.startswith("holder_inactive：") and "企业" in said
    perms.companies_off.clear()
    assert await _reason(client, "crm", keys[ALICE]["secret"]) == (200, "ok")


async def test_not_being_able_to_ask_is_said_as_such(
    client: httpx.AsyncClient, perms: FakePermissions, keys: dict[str, dict[str, Any]]
) -> None:
    perms.down = True
    for service in ("crm", "open"):
        status, said = await _reason(client, service, keys[ALICE]["secret"])
        assert status == 503 and said.startswith("authz_unavailable：") and "稍后" in said


async def test_what_the_gateway_knows_itself_is_checked_first(
    client: httpx.AsyncClient, perms: FakePermissions, keys: dict[str, dict[str, Any]]
) -> None:
    secret = keys[ALICE]["secret"]
    url = f"/api/v1/services/crm/grants/{keys[ALICE]['id']}"
    assert (await client.delete(url, headers=as_user(ADMIN))).status_code == 200
    asked = perms.holder_checks
    assert (await _reason(client, "nope", secret))[1].startswith("service_not_found")
    assert (await _reason(client, "crm", secret))[1].startswith("forbidden")
    assert (await _reason(client, "crm", "nope"))[1].startswith("key_invalid")
    assert perms.holder_checks == asked


async def test_only_a_valid_answer_is_remembered() -> None:
    state = {"status": "active", "can_access": True}
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        user = {"id": ALICE, "status": state["status"], "tenant_id": TEST_TENANT}
        return httpx.Response(200, json={"user": user, "can_access": state["can_access"]})

    uc = UserCenterGateway("http://uc", transport=httpx.MockTransport(handle))
    tenant = UUID(TEST_TENANT)
    try:
        for _ in range(3):
            assert (await uc.authz(ALICE, tenant)).can_access
        assert len(asked) == 1

        state["can_access"] = False
        for _ in range(2):
            assert not (await uc.authz(ROBOT, tenant)).can_access
        assert len(asked) == 3
        state["can_access"] = True
        assert (await uc.authz(ROBOT, tenant)).can_access
    finally:
        await uc.aclose()
