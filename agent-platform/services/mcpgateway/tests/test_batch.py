from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from atlas_mcpgateway.access.usercenter import (
    DATA_SERVER,
    DATA_TOOL,
    NewObject,
    UserCenterGateway,
)
from atlas_mcpgateway.db.session import get_engine
from atlas_mcpgateway.errors import Conflict
from gateway_testkit import (
    ADMIN,
    ALICE,
    ATLAS,
    BOB,
    FakePermissions,
    add_service,
    agent_key,
    apply_user_key,
    as_user,
    grant,
    members_of,
)
from sqlalchemy import event

TOOLS = ["get_customer", "search_customers"]


def _by_hand(base: str) -> dict[str, Any]:
    return {"kind": "rest", "base_url": base}


def _tool(name: str) -> dict[str, Any]:
    mapping = {"method": "GET", "path": "/x", "params": []}
    return {"name": name, "description": "查", "effect": "read", "mapping": mapping}


async def _rest(client: httpx.AsyncClient, base: str, name: str) -> None:
    await add_service(client, _by_hand(base), name=name, tools=[_tool(x) for x in TOOLS])


class Count:
    sql = 0


@contextmanager
def counting() -> Iterator[Count]:
    count = Count()

    def one(*_: Any) -> None:
        count.sql += 1

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", one)
    try:
        yield count
    finally:
        event.remove(engine, "before_cursor_execute", one)


async def _cost(client: httpx.AsyncClient, perms: FakePermissions, *reqs: Any) -> list[Any]:
    out = []
    for method, path, headers, body in reqs:
        asked = perms.calls
        with counting() as n:
            r = await client.request(method, path, headers=headers, json=body)
        assert r.status_code < 300, r.text
        out.append((path, perms.calls - asked, n.sql))
    return out


async def test_cost_does_not_grow_with_rows(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await agent_key(client, "a0")

    async def grow(names: list[str], agents: list[str], people: list[str]) -> None:
        for name in names:
            await _rest(client, upstream_base, name)
            assert (await grant(client, name, ALICE, TOOLS)).status_code == 200
        for code in agents:
            await agent_key(client, code)
            assert (await grant(client, "one", code, TOOLS)).status_code == 200
        for uid in people:
            perms.accounts[uid] = {**perms.accounts[BOB], "id": uid}
            assert (await grant(client, "one", uid, TOOLS)).status_code == 200
            await apply_user_key(client, uid)

    def requests(members: list[str]) -> list[Any]:
        given = [{"kind": "agent", "id": m, "tools": TOOLS} for m in members]
        client_key = "/internal/client-keys?client_type=Agent&client_code=a0"
        scope = "/api/v1/services/one/scope"
        return [
            ("GET", "/api/v1/keys?limit=100", as_user(ADMIN), None),
            ("GET", "/api/v1/services", as_user(ALICE), None),
            ("GET", "/api/v1/services", as_user(ADMIN), None),
            ("GET", scope, as_user(ADMIN), None),
            ("PUT", f"{scope}/members", as_user(ADMIN), {"members": given}),
            ("GET", "/internal/metadata", ATLAS, None),
            ("GET", client_key, ATLAS, None),
        ]

    await grow(["one"], ["a1"], [ADMIN])
    before = await _cost(client, perms, *requests(["a1"]))
    names, agents = ["two", "three", "four"], ["b1", "b2", "b3"]
    people = [f"00000000-0000-7000-8000-0000000001{i:02d}" for i in range(3)]
    await grow(names, agents, people)
    after = await _cost(client, perms, *requests(["a1", *agents]))
    assert [c[1:] for c in after] == [c[1:] for c in before], list(zip(before, after, strict=True))
    listed = (await client.get("/api/v1/services", headers=as_user(ALICE))).json()
    assert {s["name"]: s["my"]["tools"] for s in listed} == dict.fromkeys(["one", *names], TOOLS)


async def test_keys_are_paged_searched_and_mine_first(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    await apply_user_key(client, ADMIN)
    await agent_key(client, "c0")
    for i in range(5):
        uid = f"00000000-0000-7000-8000-0000000002{i:02d}"
        name = f"客服 {i}" if i % 2 else f"100% {i}"
        perms.accounts[uid] = {**perms.accounts[BOB], "id": uid, "name": name}
        await apply_user_key(client, uid)

    async def names(query: str) -> tuple[list[str], int]:
        r = (await client.get(f"/api/v1/keys?{query}", headers=as_user(ADMIN))).json()
        return [k["name"] for k in r["data"]], r["total"]

    assert await names("limit=3") == (["管理员", "100% 4", "客服 3"], 6)
    assert await names("limit=3&offset=3") == (["100% 2", "客服 1", "100% 0"], 6)
    assert await names("q=客服") == (["客服 3", "客服 1"], 2)
    assert (await names("q=100%25"))[1] == 3
    assert await names("status=blocked") == ([], 0)
    assert (await client.get("/api/v1/keys?limit=500", headers=as_user(ADMIN))).status_code == 422


async def test_several_members_change_together(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _rest(client, upstream_base, "one")
    await agent_key(client, "agt_1")

    async def put(*members: tuple[str, str, list[str] | None]) -> httpx.Response:
        body = {"members": [{"kind": k, "id": i, "tools": tools} for k, i, tools in members]}
        url = "/api/v1/services/one/scope/members"
        return await client.put(url, json=body, headers=as_user(ADMIN))

    await put(("agent", "agt_1", None), ("person", ALICE, TOOLS))
    assert await members_of(client, "one") == {"agt_1": None, ALICE: TOOLS}
    await put(("agent", "agt_1", TOOLS[:1]), ("person", BOB, None))
    now = {"agt_1": TOOLS[:1], ALICE: TOOLS, BOB: None}
    assert await members_of(client, "one") == now

    r = await put(("agent", "agt_1", None), ("person", ALICE, ["nope"]))
    assert r.status_code == 400
    assert await members_of(client, "one") == now, "一个不对，都不改"


class _Center:
    def __init__(self, reply: Any) -> None:
        self.seen: list[tuple[str, dict[str, Any]]] = []
        self.uc = UserCenterGateway("http://uc", transport=httpx.MockTransport(self._handle))
        self._reply = reply

    def _handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.seen.append((request.url.path, body))
        status, out = self._reply(body)
        return httpx.Response(status, json=out)


async def test_client_asks_in_batches() -> None:
    def reply(body: dict[str, Any]) -> tuple[int, Any]:
        return 200, {
            "users": {
                u: {
                    DATA_SERVER: {"items": {"crm": "READ"}, "type_permission": "NONE"},
                    DATA_TOOL: {"items": {"jira/search": "READ"}, "type_permission": "NONE"},
                }
                for u in body["user_ids"]
                if u != "gone"
            }
        }

    center = _Center(reply)
    found = await center.uc.key_access([f"u{i}" for i in range(500)] + ["gone"])
    assert [len(body["user_ids"]) for _, body in center.seen] == [500, 1]
    assert "gone" not in found and found["u0"].allows("jira", "search")
    assert found["u0"].allows("crm", "x") and not found["u0"].allows("jira", "create")

    center = _Center(lambda _: (404, {"code": "DATA_TYPE_NOT_FOUND"}))
    assert await center.uc.key_access(["u"]) == {}
    assert await center.uc.owned("u") == (frozenset(), False)
    center.seen.clear()
    await center.uc.revoke([], "op")
    await center.uc.grant(DATA_TOOL, [], "op", level="READ", users=["u"])
    assert await center.uc.acl(DATA_TOOL, []) == {} and center.seen == []


async def test_client_registers_without_operator() -> None:
    center = _Center(lambda _: (403, {"code": "OWNER_REQUIRED"}))
    with pytest.raises(Conflict):
        await center.uc.register(DATA_TOOL, [NewObject("crm/a", "A", ("o",), ("r",))])
    [(path, body)] = center.seen
    assert path == "/open/v1/data-permissions/objects/batch" and body["operator_id"] is None
    assert [(g["permission"], g["subject_id"]) for g in body["objects"][0]["grants"]] == [
        ("OWNER", "o"),
        ("READ", "r"),
    ]
