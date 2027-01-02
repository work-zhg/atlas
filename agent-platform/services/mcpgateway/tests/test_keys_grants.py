from __future__ import annotations

from typing import Any

import httpx
import mock_pg
import pytest
from atlas_mcpgateway.access.usercenter import DATA_SERVER
from atlas_mcpgateway.keys.repository import ApiKeyRepository
from gateway_testkit import (
    ADMIN,
    ALICE,
    ATLAS,
    BOB,
    CAROL,
    CRM,
    ROBOT,
    FakePermissions,
    add_service,
    agent_key,
    apply_user_key,
    as_user,
    grant,
    mcp_client,
    members_of,
    rest_at,
    revoke,
)


async def _crm(client: httpx.AsyncClient, base: str, *, everyone: bool = False) -> None:
    await add_service(client, rest_at(base), name="crm", keep=CRM, everyone=everyone)


async def test_user_key_lifecycle(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base, everyone=True)
    key = await apply_user_key(client, ALICE)
    assert key["secret"].startswith("mk-")
    assert key["masked"] == f"mk-…{key['secret'][-4:]}"
    assert key["user_uid"] == ALICE
    assert perms.stand_in_rows == {}
    again = await client.post("/api/v1/keys/me", headers=as_user(ALICE))
    assert again.status_code == 409

    mine = (await client.get("/api/v1/keys/me", headers=as_user(ALICE))).json()
    assert "secret" not in mine

    reset = (await client.post("/api/v1/keys/me/reset", headers=as_user(ALICE))).json()
    assert reset["secret"] != key["secret"]
    assert (reset["id"], reset["user_uid"]) == (key["id"], ALICE)
    with pytest.raises(Exception, match="API Key 无效或已停用"):
        async with mcp_client(app, "crm", key["secret"]) as c:
            await c.list_tools()

    assert (await client.post("/api/v1/keys/me/block", headers=as_user(ALICE))).status_code == 200
    with pytest.raises(Exception, match="API Key 无效或已停用"):
        async with mcp_client(app, "crm", reset["secret"]) as c:
            await c.list_tools()
    assert (await client.post("/api/v1/keys/me/unblock", headers=as_user(ALICE))).status_code == 200
    async with mcp_client(app, "crm", reset["secret"]) as c:
        assert await c.list_tools()


async def test_a_member_can_be_added_before_having_a_key(
    app: Any, client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    r = await grant(client, "crm", ALICE, ["get_customer"])
    assert r.status_code == 200, r.text
    [member] = r.json()["members"]
    assert member == {"kind": "person", "id": ALICE, "name": "alice", "tools": ["get_customer"]}

    me = (await client.get("/api/v1/me", headers=as_user(ALICE))).json()
    assert me["has_key"] is False
    assert (await client.get("/api/v1/keys/me", headers=as_user(ALICE))).json() is None
    assert (await client.get("/api/v1/keys", headers=as_user(ADMIN))).json()["total"] == 0
    for action in ("reset", "block"):
        r = await client.post(f"/api/v1/keys/me/{action}", headers=as_user(ALICE))
        assert r.status_code == 404

    key = await apply_user_key(client, ALICE)
    async with mcp_client(app, "crm", key["secret"]) as c:
        assert [t.name for t in await c.list_tools()] == ["get_customer"]


async def test_who_cannot_be_added(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    perms.accounts[BOB]["status"] = "disabled"
    nobody = "00000000-0000-7000-8000-00000000dead"
    for who, said in ((BOB, "已停用"), (ROBOT, "数字员工"), (nobody, "找不到这位成员")):
        r = await grant(client, "crm", who)
        assert r.status_code == 400 and said in r.json()["message"], r.text
    for tools, said in (([], "至少选择一个工具"), (["nope"], "没有工具")):
        r = await grant(client, "crm", ALICE, tools)
        assert r.status_code == 400 and said in r.json()["message"], r.text
    assert await members_of(client, "crm") == {}


async def test_managers_can_only_block_the_keys_of_members(client: httpx.AsyncClient) -> None:
    key = await apply_user_key(client, ALICE)
    robot = (await agent_key(client, "agt_1"))["key_uid"]
    listed = (await client.get("/api/v1/keys", headers=as_user(ADMIN))).json()
    assert [k["id"] for k in listed["data"]] == [key["id"]] and "secret" not in listed["data"][0]
    assert (await client.get("/api/v1/keys", headers=as_user(ALICE))).status_code == 403

    for action, status in (("block", "blocked"), ("unblock", "active")):
        url = f"/api/v1/keys/{key['id']}/{action}"
        assert (await client.post(url, headers=as_user(BOB))).status_code == 403
        assert (await client.post(url, headers=as_user(ADMIN))).json()["status"] == status
    r = await client.post(f"/api/v1/keys/{robot}/block", headers=as_user(ADMIN))
    assert r.status_code == 403 and "由系统管理" in r.json()["message"]


async def test_agent_key_via_internal_api(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    view = await agent_key(client, "agt_1", name="代码评审助手")
    assert view["status"] == "active" and view["key"].startswith("mk-")
    assert view["servers"] == []
    assert (await agent_key(client, "agt_1"))["key_uid"] == view["key_uid"]
    assert perms.stand_in_rows == {}

    assert (await grant(client, "crm", "agt_1", ["get_customer"])).status_code == 200
    got = (
        await client.get(
            "/internal/client-keys",
            params={"client_type": "Agent", "client_code": "agt_1"},
            headers=ATLAS,
        )
    ).json()
    assert got["servers"] == [{"name": "crm", "tools": ["get_customer"]}]

    async with mcp_client(app, "crm", got["key"], **{"X-Uid": BOB}) as c:
        await c.call_tool_mcp("get_customer", {"id": "C1"})

    r = await client.patch(
        "/internal/client-keys",
        json={"client_type": "Agent", "client_code": "agt_1", "name": "改名了"},
        headers=ATLAS,
    )
    assert r.json()["name"] == "改名了"
    gone = await client.delete(
        "/internal/client-keys",
        params={"client_type": "Agent", "client_code": "agt_1"},
        headers=ATLAS,
    )
    assert gone.json() == {"deleted": True}
    assert mock_pg.rows("mcp_key_scope") == []


async def _internal_key(client: httpx.AsyncClient, code: str, holder: str | None) -> httpx.Response:
    body = {"client_type": "Agent", "client_code": code, "holder_uid": holder}
    return await client.post("/internal/client-keys", json=body, headers=ATLAS)


async def test_internal_api_checks_caller_app(client: httpx.AsyncClient) -> None:
    body = {"client_type": "Agent", "client_code": "x", "holder_uid": ROBOT}
    assert (await client.post("/internal/client-keys", json=body)).status_code == 403
    assert (
        await client.post(
            "/internal/client-keys", json={**body, "client_type": "Nope"}, headers=ATLAS
        )
    ).status_code == 404
    bind = {"client_type": "Agent", "holders": {"x": ROBOT}}
    assert (await client.put("/internal/client-keys/holders", json=bind)).status_code == 403


async def test_an_agent_key_is_bound_to_a_digital_employee_for_good(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    other = "00000000-0000-7000-8000-0000000000d1"
    perms.accounts[other] = {**perms.accounts[ROBOT], "id": other, "status": "disabled"}
    for holder, said in ((None, "holder_uid"), (ALICE, "数字员工"), (other, "已停用")):
        r = await _internal_key(client, "agt_1", holder)
        assert r.status_code == 400 and said in r.json()["message"], r.text

    key = (await _internal_key(client, "agt_1", ROBOT)).json()["key_uid"]
    for holder in (None, ROBOT):
        r = await _internal_key(client, "agt_1", holder)
        assert r.status_code == 200 and r.json()["key_uid"] == key
    r = await _internal_key(client, "agt_1", ALICE)
    assert r.status_code == 409 and "绑定不能改" in r.json()["message"]
    [row] = mock_pg.rows("mcp_api_key")
    assert str(row["client_uid"]) == ROBOT


async def test_an_agent_without_a_key_gets_one_when_a_manager_adds_it(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    await client.post(
        "/api/v1/services/crm/owners", json={"user_id": CAROL}, headers=as_user(ADMIN)
    )
    agent = {"kind": "agent", "id": "agt_9", "name": "数据分析助手"}

    async def add(by: str, **more: str) -> httpx.Response:
        body = {"members": [{**agent, **more}]}
        url = "/api/v1/services/crm/scope/members"
        return await client.put(url, json=body, headers=as_user(by))

    for r in (await add(ADMIN), await add(CAROL, holder_uid=ROBOT)):
        assert r.status_code == 400 and "「数据分析助手」还没有准备好" in r.json()["message"]
    assert (await add(ADMIN, holder_uid=ROBOT)).status_code == 200
    got = await client.get(
        "/internal/client-keys",
        params={"client_type": "Agent", "client_code": "agt_9"},
        headers=ATLAS,
    )
    assert got.json()["servers"] == [{"name": "crm", "tools": sorted(CRM)}]
    assert (await add(CAROL)).status_code == 200


async def test_agents_can_be_found_by_whoever_sets_the_scope(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    await agent_key(client, "a-1", name="销售助手")
    await agent_key(client, "a-2", name="客服助手")
    await apply_user_key(client, ALICE)

    async def found(q: str) -> list[str]:
        r = await client.get("/api/v1/agents", params={"q": q}, headers=as_user(ADMIN))
        assert r.status_code == 200, r.text
        return sorted(one["id"] for one in r.json())

    assert await found("") == ["a-1", "a-2"]
    assert await found("销售") == ["a-1"]
    assert (await client.get("/api/v1/agents", headers=as_user(ALICE))).status_code == 403


async def test_metadata_marks_disabled_tools(client: httpx.AsyncClient, upstream_base: str) -> None:
    await _crm(client, upstream_base)
    off = {"tools": ["create_ticket"], "active": False}
    await client.post("/api/v1/services/crm/tools/status", json=off, headers=as_user(ADMIN))
    meta = (await client.get("/internal/metadata")).json()["services"][0]
    assert meta["review_required"] is False
    tools = {t["name"]: t for t in meta["tools"]}
    assert tools["create_ticket"]["status"] == "invalid"
    assert tools["create_ticket"]["issues"] == ["MCP 管理员没有启用这个工具"]
    assert tools["get_customer"]["status"] == "ok"


async def test_only_owners_grant_and_take_back(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    assert (await grant(client, "crm", ALICE, by=CAROL)).status_code == 403

    r = await client.post(
        "/api/v1/services/crm/owners", json={"user_id": CAROL}, headers=as_user(ADMIN)
    )
    assert r.status_code == 200, r.text
    assert {o["user_id"] for o in r.json()["owners"]} == {ADMIN, CAROL}
    r = await grant(client, "crm", ALICE, ["get_customer"], by=CAROL)
    assert r.status_code == 200, r.text
    assert await members_of(client, "crm", by=CAROL) == {ALICE: ["get_customer"]}

    await client.post("/api/v1/services/crm/owners", json={"user_id": BOB}, headers=as_user(CAROL))
    await grant(client, "crm", ALICE, by=BOB)
    assert await members_of(client, "crm") == {ALICE: None}
    r = await revoke(client, "crm", ALICE, by=BOB)
    assert r.json()["members"] == []

    r = await client.delete(f"/api/v1/services/crm/owners/{BOB}", headers=as_user(ADMIN))
    assert perms.owners_of(DATA_SERVER, "crm") == {ADMIN, CAROL}
    assert (await grant(client, "crm", ALICE, by=BOB)).status_code == 403
    assert set(perms.objects) == {(DATA_SERVER, "crm")}


async def test_managing_mcp_is_not_enough_to_grant(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    await client.post(
        "/api/v1/services/crm/owners", json={"user_id": CAROL}, headers=as_user(ADMIN)
    )
    perms.type_owners[DATA_SERVER].clear()
    r = await client.delete(f"/api/v1/services/crm/owners/{ADMIN}", headers=as_user(CAROL))
    assert r.status_code == 200, r.text

    assert (await grant(client, "crm", ALICE, by=ADMIN)).status_code == 403
    assert (await revoke(client, "crm", ALICE, by=ADMIN)).status_code == 403
    r = await client.put(
        "/api/v1/services/crm/scope", json={"everyone": True}, headers=as_user(ADMIN)
    )
    assert r.status_code == 403
    r = await client.delete(f"/api/v1/services/crm/owners/{CAROL}", headers=as_user(ADMIN))
    assert r.status_code == 403
    assert (await grant(client, "crm", ALICE, by=CAROL)).status_code == 200

    shown = await client.get("/api/v1/services/crm/scope", headers=as_user(ADMIN))
    assert shown.status_code == 200 and shown.json()["can_edit"] is False
    assert len(shown.json()["members"]) == 1
    detail = (await client.get("/api/v1/services/crm", headers=as_user(ADMIN))).json()
    assert (detail["can_manage"], detail["can_assign"]) == (True, False)
    r = await client.get("/api/v1/services/crm/scope", headers=as_user(ALICE))
    assert r.status_code == 403


async def test_the_key_decides_not_the_person(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    alice, bob = await apply_user_key(client, ALICE), await apply_user_key(client, BOB)
    perms.give(DATA_SERVER, "crm", BOB)
    await grant(client, "crm", ALICE)

    async with mcp_client(app, "crm", alice["secret"]) as c:
        assert len(await c.list_tools()) == 3
    with pytest.raises(Exception, match="没有权限使用"):
        async with mcp_client(app, "crm", bob["secret"]) as c:
            await c.list_tools()


async def test_members_stay_when_a_service_opens_to_everyone_and_back(
    app: Any, client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    alice, bob = await apply_user_key(client, ALICE), await apply_user_key(client, BOB)
    await grant(client, "crm", ALICE, ["get_customer"])

    async def open_to(everyone: bool) -> None:
        r = await client.put(
            "/api/v1/services/crm/scope", json={"everyone": everyone}, headers=as_user(ADMIN)
        )
        assert r.status_code == 200 and r.json()["everyone"] is everyone

    await open_to(True)
    for key in (alice, bob):
        async with mcp_client(app, "crm", key["secret"]) as c:
            assert len(await c.list_tools()) == 3
    await open_to(False)
    async with mcp_client(app, "crm", alice["secret"]) as c:
        assert [t.name for t in await c.list_tools()] == ["get_customer"]
    with pytest.raises(Exception, match="没有权限使用"):
        async with mcp_client(app, "crm", bob["secret"]) as c:
            await c.list_tools()


async def test_everyone_sees_what_is_enabled_but_not_how_it_is_connected(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    await agent_key(client, "agt_1")
    await grant(client, "crm", "agt_1")
    await grant(client, "crm", BOB, ["get_customer"])

    for who, scope, tools in ((ALICE, "none", []), (BOB, "tools", ["get_customer"])):
        [seen] = (await client.get("/api/v1/services", headers=as_user(who))).json()
        assert seen["my"] == {"owner": False, "scope": scope, "tools": tools}
        assert seen["manage"] is None and seen["agents"] == ["agt_1"]
        assert [o["name"] for o in seen["owners"]] == ["管理员"]
        detail = (await client.get("/api/v1/services/crm", headers=as_user(who))).json()
        assert detail["manage"] is None and detail["skipped"] == []
        assert sorted(t["name"] for t in detail["tools"]) == sorted(CRM)
        assert all(t["mapping"] is None for t in detail["tools"])
    [seen] = (await client.get("/api/v1/services", headers=as_user(ADMIN))).json()
    assert seen["manage"]["people"] == 1 and seen["manage"]["credential"]["hint"]

    await client.post("/api/v1/services/crm/disable", headers=as_user(ADMIN))
    assert (await client.get("/api/v1/services", headers=as_user(BOB))).json() == []
    assert (await client.get("/api/v1/services/crm", headers=as_user(BOB))).status_code == 404
    [seen] = (await client.get("/api/v1/services", headers=as_user(ADMIN))).json()
    assert seen["status"] == "disabled"


async def test_user_center_down_denies(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    key = await apply_user_key(client, ALICE)
    await grant(client, "crm", ALICE)
    perms.down = True
    r = await client.post(
        "/mcp/crm",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={
            "Authorization": f"Bearer {key['secret']}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert r.status_code == 503
    assert r.json()["error"]["data"]["reason"] == "authz_unavailable"


async def test_spans_carry_gateway_attributes(
    app: Any, client: httpx.AsyncClient, spans: Any, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    key = await apply_user_key(client, ALICE)
    await grant(client, "crm", ALICE, ["get_customer"])
    spans.clear()
    async with mcp_client(app, "crm", key["secret"]) as c:
        await c.call_tool_mcp("get_customer", {"id": "C1"})
    finished = spans.get_finished_spans()
    call = next(s for s in finished if s.name == "tools/call get_customer")
    assert call.attributes["mcp.gateway.tool"] == "get_customer"
    assert call.attributes["mcp.gateway.outcome"] == "ok"
    http = next(s for s in finished if s.name == "GET /customers/{id}")
    assert http.parent is not None and http.context.trace_id == call.context.trace_id
    outer = [s for s in finished if s.name == "POST /mcp/crm"]
    assert outer and outer[-1].attributes["mcp.gateway.key_id"] == key["id"]
    assert all("C1" not in str(dict(s.attributes or {})) for s in finished)

    spans.clear()
    r = await client.post(
        "/mcp/crm",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": "Bearer nope", "Accept": "application/json, text/event-stream"},
    )
    assert r.status_code == 401
    rejected = next(s for s in spans.get_finished_spans() if s.name == "POST /mcp/crm")
    assert rejected.attributes["error.type"] == "key_invalid"


async def test_managers_adding_the_same_members_at_once_share_their_places(
    client: httpx.AsyncClient, upstream_base: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _crm(client, upstream_base)
    assert (await grant(client, "crm", ALICE)).status_code == 200
    look, late = ApiKeyRepository.of_users, [True]

    async def stale(self: ApiKeyRepository, uids: Any) -> Any:
        return {} if late and late.pop() else await look(self, uids)

    monkeypatch.setattr(ApiKeyRepository, "of_users", stale)
    both = [{"kind": "person", "id": who, "tools": ["get_customer"]} for who in (ALICE, BOB)]
    r = await client.put(
        "/api/v1/services/crm/scope/members", json={"members": both}, headers=as_user(ADMIN)
    )
    assert r.status_code == 200, r.text
    assert {m["id"]: m["tools"] for m in r.json()["members"]} == {
        ALICE: ["get_customer"],
        BOB: ["get_customer"],
    }
    assert len(mock_pg.rows("mcp_api_key")) == 2


async def test_two_requests_for_the_key_of_one_agent_get_the_same_key(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = (await _internal_key(client, "agt_1", ROBOT)).json()["key_uid"]
    look, late = ApiKeyRepository.owned_by, [True]

    async def stale(self: ApiKeyRepository, whose: Any) -> Any:
        return None if late and late.pop() else await look(self, whose)

    monkeypatch.setattr(ApiKeyRepository, "owned_by", stale)
    r = await _internal_key(client, "agt_1", ROBOT)
    assert r.status_code == 200 and r.json()["key_uid"] == first, r.text
