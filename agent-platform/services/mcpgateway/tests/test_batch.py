"""列表分页；一页要的东西各一次取全：问用户中心的次数、查库的条数不随行数增长。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from atlas_mcpgateway.access.usercenter import (
    BATCH_MAX,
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
    agent_key,
    apply_user_key,
    as_user,
    grant,
    key_id_of,
)
from sqlalchemy import event

TOOLS = ["get_customer", "search_customers"]


async def _rest(client: httpx.AsyncClient, base: str, name: str, **kw: Any) -> None:
    body = {
        "kind": "rest",
        "name": name,
        "visibility": "private",
        "connection": {"base_url": base},
        "credential": {"type": "none"},
        **kw,
    }
    r = await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    for tool in TOOLS:
        r = await client.post(
            f"/api/v1/services/{name}/tools",
            json={
                "name": tool,
                "description": "查",
                "effect": "read",
                "mapping": {"method": "GET", "path": "/x", "params": []},
            },
            headers=as_user(ADMIN),
        )
        assert r.status_code == 201, r.text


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
    """每个请求 → (问用户中心几次, 查库几条)。"""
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
    mine = await apply_user_key(client, ALICE)
    subject = (await agent_key(client, "a0"))["key_uid"]
    key = await key_id_of(client, subject)

    async def grow(names: list[str], agents: list[str]) -> None:
        for name in names:
            await _rest(client, upstream_base, name)
            assert (await grant(client, name, mine["id"], "tools", TOOLS)).status_code == 200
        for code in agents:
            k = await key_id_of(client, (await agent_key(client, code))["key_uid"])
            assert (await grant(client, names[0], k, "tools", TOOLS)).status_code == 200

    def requests(services: list[str]) -> list[Any]:
        scopes = {"grants": [{"service": s, "scope": "tools", "tools": TOOLS} for s in services]}
        none = {"grants": [{"service": s, "scope": "none", "tools": []} for s in services]}
        client_key = "/internal/client-keys?client_type=Agent&client_code=a0"
        return [
            ("GET", "/api/v1/keys?limit=100", as_user(ADMIN), None),
            ("GET", "/api/v1/services", as_user(ALICE), None),
            ("GET", "/api/v1/services/one/grants", as_user(ADMIN), None),
            ("PUT", f"/api/v1/keys/{key}/grants", as_user(ADMIN), scopes),
            ("PUT", f"/api/v1/keys/{key}/grants", as_user(ADMIN), none),
            ("GET", "/internal/metadata", ATLAS, None),
            ("GET", client_key, ATLAS, None),
        ]

    await grow(["one"], ["a1"])
    before = await _cost(client, perms, *requests(["one"]))
    names = ["two", "three", "four"]
    await grow(names, ["b1", "b2", "b3"])
    after = await _cost(client, perms, *requests(["one", *names]))
    assert [c[1:] for c in after] == [c[1:] for c in before], list(zip(before, after, strict=True))
    listed = (await client.get("/api/v1/keys?limit=100", headers=as_user(ADMIN))).json()
    by_id = {k["id"]: {g["service"] for g in k["grants"]} for k in listed["data"]}
    assert by_id[mine["id"]] == {"one", *names} and by_id[key] == set()


async def test_keys_are_paged_searched_and_mine_first(client: httpx.AsyncClient) -> None:
    await apply_user_key(client, ADMIN)
    await apply_user_key(client, BOB)
    for i in range(5):
        await agent_key(client, f"c{i}", name=f"客服 {i}" if i % 2 else f"100% {i}")

    async def names(query: str) -> tuple[list[str], int]:
        r = (await client.get(f"/api/v1/keys?{query}", headers=as_user(ADMIN))).json()
        return [k["name"] for k in r["data"]], r["total"]

    assert await names("limit=3") == (["管理员", "100% 4", "客服 3"], 7)
    assert await names("limit=3&offset=3") == (["100% 2", "客服 1", "100% 0"], 7)
    assert await names("limit=3&offset=6") == (["bob"], 7)
    assert await names("key_type=client&q=客服") == (["客服 3", "客服 1"], 2)
    # 关键字里的 % 是普通字符
    assert (await names("q=100%25"))[1] == 3
    assert await names("status=blocked") == ([], 0)
    assert (await client.get("/api/v1/keys?limit=500", headers=as_user(ADMIN))).status_code == 422

    options = await client.get(
        "/api/v1/key-options?key_type=client&client_code=c0&client_code=zz", headers=as_user(ADMIN)
    )
    assert [k["client_code"] for k in options.json()] == ["c0"]
    assert (
        len((await client.get("/api/v1/key-options?limit=2", headers=as_user(ADMIN))).json()) == 2
    )


async def test_scopes_of_several_services_change_together(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    for name in ("one", "two"):
        await _rest(client, upstream_base, name)
    key = await apply_user_key(client, ALICE)
    uid = key["subject_uid"]

    async def put(*grants: tuple[str, str, list[str]]) -> httpx.Response:
        body = {"grants": [{"service": s, "scope": k, "tools": t} for s, k, t in grants]}
        return await client.put(
            f"/api/v1/keys/{key['id']}/grants", json=body, headers=as_user(ADMIN)
        )

    r = await put(("one", "all", []), ("two", "tools", TOOLS))
    assert [(s["service"], s["scope"]) for s in r.json()] == [("one", "all"), ("two", "tools")]
    # 反过来：服务级收回、工具级减一个
    r = await put(("one", "tools", TOOLS[:1]), ("two", "tools", TOOLS[1:]))
    assert [(s["service"], s["tools"]) for s in r.json()] == [
        ("one", TOOLS[:1]),
        ("two", TOOLS[1:]),
    ]
    assert perms.readers(DATA_SERVER, "one") == set()
    # 有一个不合规：都不改
    r = await put(("one", "none", []), ("two", "tools", ["nope"]))
    assert r.status_code == 400
    assert perms.readers(DATA_TOOL, f"one/{TOOLS[0]}") == {uid}
    assert (await put(("one", "all", []), ("one", "none", []))).status_code == 400
    assert (await put(("nope", "all", []))).status_code == 404


# ───────────────────────────── 真的客户端：发出去的请求、分批、错误口径


class _Center:
    """开放接口的替身：记下请求，按约定的形状回。"""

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
    found = await center.uc.key_access([f"u{i}" for i in range(BATCH_MAX)] + ["gone"])
    assert [len(body["user_ids"]) for _, body in center.seen] == [BATCH_MAX, 1]
    assert "gone" not in found and found["u0"].allows("jira", "search")
    assert found["u0"].allows("crm", "x") and not found["u0"].allows("jira", "create")

    center = _Center(lambda _: (404, {"code": "DATA_TYPE_NOT_FOUND"}))
    assert await center.uc.key_access(["u"]) == {}
    assert await center.uc.owned("u") == (frozenset(), False)
    # 没有要问的就不发请求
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
