from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_ucclient import (
    Accessible,
    AuthzSnapshot,
    BatchCache,
    Fault,
    Grant,
    Level,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
    identity_headers,
)

TENANT = UUID(int=10)


def client(handler: Callable[[httpx.Request], httpx.Response], **kw: Any) -> UserCenterClient:
    return UserCenterClient(
        "http://uc/", app_name="报表平台", transport=httpx.MockTransport(handler), **kw
    )


def replying(status: int, body: Any = None) -> UserCenterClient:
    return client(lambda _: httpx.Response(status, json=body or {}))


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (503, "", Fault.UNAVAILABLE),
        (403, "MISSING_CALLER_APP", Fault.UNAVAILABLE),
        (401, "", Fault.UNAVAILABLE),
        (403, "APP_NOT_ENABLED", Fault.APP_NOT_ENABLED),
        (403, "OWNER_REQUIRED", Fault.NOT_OWNER),
        (403, "NOT_DATA_OWNER", Fault.NOT_OWNER),
        (409, "LAST_DATA_OWNER", Fault.LAST_OWNER),
        (409, "SOMETHING_ELSE", Fault.CONFLICT),
        (404, "ACL_NOT_FOUND", Fault.NOT_FOUND),
        (422, "VALIDATION_FAILED", Fault.INVALID),
    ],
)
async def test_failures_are_told_apart_by_what_to_do(status: int, code: str, kind: Fault) -> None:
    with pytest.raises(UserCenterFault) as caught:
        await replying(status, {"code": code, "message": "原话"}).revoke("acl-1", uuid4())
    assert caught.value.kind is kind
    assert (caught.value.status, caught.value.code) == (status, code)


async def test_a_tenant_without_the_app_is_told_which_app() -> None:
    with pytest.raises(UserCenterFault, match="这个企业没有开通「报表平台」"):
        await replying(403, {"code": "APP_NOT_ENABLED", "message": "x"}).authz("u")


async def test_unreachable_and_unreadable_answers_are_unavailable() -> None:
    def refuse(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    for uc in (client(refuse), client(lambda _: httpx.Response(502, text="<html>"))):
        with pytest.raises(UserCenterFault) as caught:
            await uc.depts()
        assert caught.value.kind is Fault.UNAVAILABLE


@pytest.mark.parametrize("status", [401, 404, 422])
async def test_someone_outside_the_tenant_is_not_found(status: int) -> None:
    with pytest.raises(UserCenterFault) as caught:
        await replying(status).authz("u", TENANT)
    assert caught.value.kind is Fault.NOT_FOUND


async def test_the_service_gets_its_own_exceptions() -> None:
    class Busy(Exception): ...

    uc = client(lambda _: httpx.Response(500), to_error=lambda fault: Busy(fault.kind))
    with pytest.raises(Busy, match="unavailable"):
        await uc.tenants()


async def test_nothing_there_means_no_permission() -> None:
    uc = replying(404, {"code": "DATA_TYPE_NOT_FOUND"})
    assert await uc.levels("Doc", ["a", "b"], "u") == {"a": "NONE", "b": "NONE"}
    assert await uc.accessible(["Doc"], ["u"]) == {}
    assert await uc.accessible_by("Doc", "u") == Accessible()
    assert await uc.acl("Doc", ["a"]) == {"a": []}
    assert await uc.holders("Doc", "a") == []
    assert await uc.user("u") is None
    await uc.rename("Doc", "a", "新名字")
    await uc.drop("Doc", ["a"])


async def test_identity_and_address_are_read_on_every_call() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=[])

    host, who = "one", "u1"
    uc = UserCenterClient(
        lambda: f"http://{host}",
        app_name="x",
        identity=lambda: {"X-Uid": who},
        transport=httpx.MockTransport(handler),
    )
    await uc.depts()
    host, who = "two", "u2"
    await uc.depts()
    await uc.acting(identity_headers("report", TENANT, "u3")).depts()
    await uc.depts()
    assert [(r.url.host, r.headers["x-uid"]) for r in seen] == [
        ("one", "u1"),
        ("two", "u2"),
        ("two", "u3"),
        ("two", "u2"),
    ]
    assert seen[2].headers["x-caller-app"] == "report"
    assert seen[2].headers["x-tenant-id"] == str(TENANT)


async def test_many_are_asked_in_batches_and_none_not_at_all() -> None:
    sizes: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        ids = json.loads(req.content)["data_ids"]
        sizes.append(len(ids))
        return httpx.Response(200, json={"levels": dict.fromkeys(ids, "READ")})

    uc = client(handler)
    got = await uc.levels("Doc", [f"d{i}" for i in range(501)] + ["d0"], "u")
    assert len(got) == 501 and set(got.values()) == {"READ"}
    assert sizes == [500, 1]
    assert await uc.levels("Doc", [], "u") == {} and sizes == [500, 1]


async def test_ids_that_are_not_uuids_do_not_spoil_the_batch() -> None:
    a, gone = str(uuid4()), str(uuid4())
    asked: list[list[str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        asked.append(json.loads(req.content)["ids"])
        return httpx.Response(200, json=[{"id": a, "name": "甲"}])

    assert await client(handler).users([a, "system", gone, a]) == {a: {"id": a, "name": "甲"}}
    assert asked == [[a, gone]]


async def test_phones_leave_out_whoever_the_user_center_does() -> None:
    a, b, gone = (str(uuid4()) for _ in range(3))

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/open/v1/users/phones"
        assert json.loads(req.content)["ids"] == [a, b, gone]
        return httpx.Response(
            200, json=[{"id": a, "phone": "13800000001"}, {"id": b, "phone": None}]
        )

    found = await client(handler).phones([a, b, gone, "system"])
    assert found == {a: "13800000001", b: None}


async def test_a_page_of_users_comes_with_the_total() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert dict(req.url.params) == {"q": "张", "page": "2", "size": "20", "types": "human"}
        return httpx.Response(200, json={"total": 21, "items": [{"id": "a", "name": "张三"}]})

    rows, total = await client(handler).users_page("张", page=2, size=20)
    assert [u["name"] for u in rows] == ["张三"] and total == 21


async def test_grants_are_written_in_one_transaction() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/open/v1/data-permissions/objects/batch"
        bodies.append(json.loads(req.content))
        return httpx.Response(201, json={})

    uc = client(handler)
    await uc.write(
        "Doc",
        {"a": [Grant.user("OWNER", "u")], "b": [Grant("READ", "dept", "d", include_sub=True)]},
        names={"a": "字" * 200},
        operator="op",
    )
    [body] = bodies
    assert body["operator_id"] == "op"
    a, b = body["objects"]
    assert len(a["data_name"]) == 100 and b["data_name"] is None
    assert b["grants"] == [
        {"permission": "READ", "subject_type": "DEPT", "subject_id": "d", "include_sub": True}
    ]


async def test_every_page_of_people_is_read() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        page = int(req.url.params["page"])
        rows = [{"id": i} for i in range((page - 1) * 200, min(page * 200, 250))]
        return httpx.Response(200, json={"total": 250, "items": rows})

    assert len(await client(handler).all_users(types="human,digital")) == 250


def test_snapshot_reads_what_is_there() -> None:
    snap = AuthzSnapshot.of(
        {
            "user": {"id": "u", "name": "甲", "status": "disabled", "tenant_id": str(TENANT)},
            "can_access": True,
            "permissions": ["a:b"],
        }
    )
    assert snap.disabled and snap.tenant == TENANT and snap.operations == {"a:b"}
    bare = AuthzSnapshot.of({})
    assert not bare.can_access and not bare.disabled and bare.tenant is None


def test_unknown_levels_are_no_permission() -> None:
    assert Level.of("write") is Level.WRITE > Level.READ
    assert Level.of("ADMIN") is Level.of(None) is Level.NONE


async def test_only_usable_snapshots_are_kept() -> None:
    calls: list[str] = []
    allowed = False

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.headers["x-tenant-id"])
        return httpx.Response(200, json={"can_access": allowed})

    uc, snapshots = client(handler), Snapshots(60)
    for _ in range(2):
        assert not (await snapshots.of(uc, "u", TENANT)).can_access
    assert len(calls) == 2
    allowed = True
    for _ in range(3):
        assert (await snapshots.of(uc, "u", TENANT)).can_access
    assert calls == [str(TENANT)] * 3
    await snapshots.of(uc, "u", UUID(int=11))
    assert calls[-1] == str(UUID(int=11)), "换一个企业要重新问"
    snapshots.forget("u", TENANT)
    await snapshots.of(uc, "u", TENANT)
    assert len(calls) == 5


async def test_the_same_question_is_asked_once_even_if_the_first_asker_leaves() -> None:
    asked: list[list[str]] = []
    release = asyncio.Event()

    async def load(keys: Any) -> dict[str, int]:
        asked.append(list(keys))
        await release.wait()
        return dict.fromkeys(keys, 1)

    cache: BatchCache[str, int] = BatchCache()
    first = asyncio.create_task(cache.get_many(["a", "b"], 60, load))
    await asyncio.sleep(0)
    second = asyncio.create_task(cache.get_many(["b", "c"], 60, load))
    await asyncio.sleep(0)
    first.cancel()
    release.set()
    assert await second == {"b": 1, "c": 1}
    assert asked == [["a", "b"], ["c"]]
    assert await cache.get_many(["a", "b", "c"], 60, load) == {"a": 1, "b": 1, "c": 1}
    assert len(asked) == 2


async def test_an_answer_from_before_a_change_is_not_kept() -> None:
    value = "旧"
    asked, release = asyncio.Event(), asyncio.Event()

    async def load() -> str:
        got = value
        asked.set()
        await release.wait()
        return got

    cache: BatchCache[str, str] = BatchCache()
    early = asyncio.create_task(cache.get("k", 60, load))
    await asked.wait()
    value = "新"
    cache.clear()
    release.set()
    assert await cache.get("k", 60, load) == "新"
    assert await early == "旧"
    assert await cache.get("k", 60, load) == "新"


async def test_failures_are_not_kept_and_the_cache_stays_small() -> None:
    tries = 0

    async def flaky() -> int:
        nonlocal tries
        tries += 1
        if tries == 1:
            raise RuntimeError("坏了")
        return tries

    cache: BatchCache[int, int] = BatchCache(maxsize=2)
    with pytest.raises(RuntimeError):
        await cache.get(0, 60, flaky)
    assert await cache.get(0, 60, flaky) == 2
    await cache.get(1, 60, flaky)
    await cache.get(2, 60, flaky)
    assert await cache.get(0, 60, flaky) == 5


async def test_only_old_rows_are_forgotten() -> None:
    cache: BatchCache[str, int] = BatchCache()

    async def load() -> int:
        return 1

    assert not cache.forget_older("a", age_s=0, ttl_s=60)
    await cache.get("a", 60, load)
    assert not cache.forget_older("a", age_s=30, ttl_s=60)
    assert cache.forget_older("a", age_s=0, ttl_s=60)
    assert not cache.forget_older("a", age_s=0, ttl_s=60)


async def test_every_digital_employee_the_app_created_is_read_page_by_page() -> None:
    uids = [str(UUID(int=i)) for i in range(1, 502)]
    asked: list[str | None] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/open/v1/digital-employees/created"
        after, size = req.url.params.get("after"), int(req.url.params["size"])
        asked.append(after)
        start = uids.index(after) + 1 if after else 0
        return httpx.Response(200, json=[{"id": u} for u in uids[start : start + size]])

    assert [d["id"] for d in await client(handler).created_digital_employees()] == uids
    assert asked == [None, uids[499]]


async def test_what_digital_employees_hold_is_read_in_batches() -> None:
    sizes: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        ids = json.loads(req.content)["ids"]
        sizes.append(len(ids))
        return httpx.Response(200, json={i: {"data": [], "roles": []} for i in ids})

    found = await client(handler).granted_to_digital_employees([f"u{i}" for i in range(501)])
    assert len(found) == 501 and sizes == [500, 1]


async def test_retiring_someone_already_gone_is_done() -> None:
    gone = replying(404, {"code": "DIGITAL_EMPLOYEE_NOT_FOUND"})
    assert await gone.retire_digital_employee("u") is True
    assert await replying(200, {"retired": True}).retire_digital_employee("u") is True
    assert await replying(200, {"retired": False}).retire_digital_employee("u") is False
    with pytest.raises(UserCenterFault) as caught:
        await replying(409, {"code": "LAST_DATA_OWNER"}).retire_digital_employee("u")
    assert caught.value.kind is Fault.LAST_OWNER
