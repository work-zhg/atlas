from __future__ import annotations

import asyncio
import json
from uuid import UUID

import httpx
import pytest
from atlas_knowledge.access.perms import Grant
from atlas_knowledge.access.usercenter import UserCenterGateway
from atlas_knowledge.errors import Conflict, Forbidden, Invalid, NotFound, Unavailable

TENANT = UUID(int=10)


def _gateway(handler: object) -> UserCenterGateway:
    return UserCenterGateway("http://uc", transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


async def test_errors_map_the_same_way_for_every_call() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        code = json.loads(req.content)["data_ids"][0]
        if code == "down":
            return httpx.Response(502)
        if code == "app-rejected":
            return httpx.Response(403, json={"message": "调用方不是 atlas"})
        if code == "gone":
            return httpx.Response(404, json={"message": "数据不存在"})
        if code == "bad":
            return httpx.Response(422, json={"message": "参数不对"})
        return httpx.Response(400, json={"code": code, "message": code})

    gw = _gateway(handler)
    with pytest.raises(Unavailable):
        await gw.levels("alice", ["down"])
    with pytest.raises(Unavailable):
        await gw.levels("alice", ["app-rejected"])
    with pytest.raises(Invalid):
        await gw.levels("alice", ["bad"])
    with pytest.raises(Forbidden):
        await gw.levels("alice", ["OWNER_REQUIRED"])
    with pytest.raises(Conflict):
        await gw.levels("alice", ["LAST_DATA_OWNER"])
    assert await gw.levels("ghost", ["gone"]) == {"gone": "NONE"}
    await gw.aclose()

    gw = _gateway(lambda _req: httpx.Response(404, json={"message": "数据不存在"}))
    assert await gw.acl("ds") == []
    await gw.aclose()

    def unreachable(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    gw = _gateway(unreachable)
    with pytest.raises(Unavailable):
        await gw.grant("ds", "alice", [Grant("READ", "user", "bob")])
    await gw.aclose()


async def test_snapshot_is_scoped_to_the_tenant_and_cached() -> None:
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if req.url.path == "/open/v1/users/ghost/authz":
            return httpx.Response(401)
        return httpx.Response(200, json={"can_access": True, "permissions": ["kb:create"]})

    gw = _gateway(handler)
    assert (await gw.snapshot("alice", TENANT)).operations == {"kb:create"}
    assert calls[-1].headers["x-tenant-id"] == str(TENANT)
    assert calls[-1].headers["x-caller-app"] == "atlas"
    await gw.snapshot("alice", TENANT)
    assert len(calls) == 1, "成功结果缓存"
    with pytest.raises(NotFound):
        await gw.snapshot("ghost", TENANT)
    with pytest.raises(NotFound):
        await gw.snapshot("ghost", TENANT)
    assert len(calls) == 3, "失败不缓存"
    await gw.aclose()


async def test_data_levels_are_cached_merged_and_dropped_on_change() -> None:
    checks: list[list[str]] = []
    lists: list[list[str]] = []

    async def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if req.url.path == "/open/v1/data-permissions/check/batch":
            checks.append(body["data_ids"])
            await asyncio.sleep(0.05)
            return httpx.Response(200, json={"levels": dict.fromkeys(body["data_ids"], "READ")})
        if req.url.path == "/open/v1/data-permissions/accessible/batch":
            lists.append(body["user_ids"])
            granted = {"items": {"ds": "READ"}, "type_permission": "NONE"}
            users = {u: {code: granted for code in body["data_codes"]} for u in body["user_ids"]}
            return httpx.Response(200, json={"users": users})
        return httpx.Response(200, json={})

    gw = _gateway(handler)
    levels = await asyncio.gather(*(gw.levels("alice", ["ds"]) for _ in range(5)))
    assert levels == [{"ds": "READ"}] * 5
    assert await gw.levels("alice", ["ds"]) == {"ds": "READ"}
    assert checks == [["ds"]]
    many = ["ds", "a", "b", "c"]
    assert await gw.levels("alice", many) == dict.fromkeys(many, "READ")
    assert checks == [["ds"], ["a", "b", "c"]]
    await asyncio.gather(gw.levels("alice", ["x", "y"]), gw.levels("alice", ["y", "z"]))
    assert checks[2:] == [["x", "y"], ["z"]]
    await gw.levels("bob", ["ds"])
    assert checks[4:] == [["ds"]], "按人分开缓存"

    assert (await gw.accessible("alice"))[0] == {"ds": "READ"}
    await gw.accessible("alice")
    assert lists == [["alice"]]

    await gw.grant("ds", "alice", [Grant("READ", "user", "carol")])
    await gw.levels("alice", ["ds"])
    await gw.accessible("alice")
    assert checks[5:] == [["ds"]]
    assert len(lists) == 2
    await gw.aclose()


async def test_a_check_sent_before_a_change_is_neither_cached_nor_joined() -> None:
    level = "WRITE"

    async def handler(req: httpx.Request) -> httpx.Response:
        nonlocal level
        if req.url.path == "/open/v1/data-permissions/check/batch":
            seen = level
            await asyncio.sleep(0.05)
            return httpx.Response(200, json={"levels": {"ds": seen}})
        level = "READ"
        return httpx.Response(200, json={})

    gw = _gateway(handler)
    early = asyncio.create_task(gw.levels("alice", ["ds"]))
    await asyncio.sleep(0.01)
    await gw.update("acl-1", "bob", level="READ", include_sub=None)
    assert await gw.levels("alice", ["ds"]) == {"ds": "READ"}
    assert await early == {"ds": "WRITE"}
    assert await gw.levels("alice", ["ds"]) == {"ds": "READ"}
    await gw.aclose()


async def test_user_names_are_fetched_in_one_call() -> None:
    calls: list[list[str]] = []
    known = {str(UUID(int=i)): f"用户{i}" for i in range(1, 6)}

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/open/v1/users/batch"
        ids = json.loads(req.content)["ids"]
        calls.append(ids)
        rows = [{"id": u, "name": known[u], "account": "x"} for u in ids if u in known]
        return httpx.Response(200, json=rows)

    gw = _gateway(handler)
    gone = str(UUID(int=99))
    assert await gw.user_names([*known, gone, "system", *known]) == known
    assert calls == [[*known, gone]]
    assert await gw.user_names([]) == {} and len(calls) == 1
    await gw.aclose()
