from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

from atlas_usercenter.db.models import DataAcl, DataObject, DataType, Dept, User
from atlas_usercenter.db.session import get_engine, get_sessionmaker
from atlas_usercenter.kernel.tenancy import platform_scope, set_tenant
from sqlalchemy import event, select
from uc_testkit import Client, OpsClient, admin_client, make_app, make_dept, make_user, root_id

H = {"X-Caller-App": "atlas"}


@contextmanager
def queries() -> Iterator[list[str]]:
    seen: list[str] = []

    def on(_c: Any, _cur: Any, statement: str, *_: Any) -> None:
        seen.append(statement)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", on)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", on)


async def _app(*codes: str) -> str:
    app_id = (await make_app("Atlas", "atlas"))["app"]["id"]
    ops = OpsClient()
    for code in codes:
        r = await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": code, "name": code})
        assert r.status_code == 201, r.text
    await ops.close()
    return app_id


async def _post(c: Client, path: str, body: Any, status: int = 200) -> Any:
    r = await c.http.post(f"/open/v1{path}", json=body, headers=H)
    assert r.status_code == status, r.text
    return r.json()


async def _write(c: Client, code: str, objects: list[dict[str, Any]], **kw: Any) -> Any:
    return await _post(
        c,
        "/data-permissions/objects/batch",
        {"data_code": code, "objects": objects, **kw},
        201,
    )


def _user(uid: str, level: str = "READ") -> dict[str, Any]:
    return {"permission": level, "subject_type": "USER", "subject_id": uid}


async def test_batch_reads_equal_single_reads() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    infra = await make_dept(c, rd, "技术中心")
    owner, _ = await make_user(c, "owner", root)
    chen, _ = await make_user(c, "chen.yun", infra)
    boss, _ = await make_user(c, "boss.all", root)
    gone, _ = await make_user(c, "gone", infra)
    await _app("Agent", "Kb")
    dept = {"permission": "WRITE", "subject_type": "DEPT", "subject_id": rd}
    await _write(
        c,
        "Agent",
        [
            {"data_id": "a1", "grants": [_user(owner, "OWNER"), {**dept, "include_sub": True}]},
            {"data_id": "a2", "grants": [_user(owner, "OWNER"), {**dept, "include_sub": False}]},
            {"data_id": "a3", "grants": [_user(owner, "OWNER"), _user(chen)]},
        ],
    )
    await _write(c, "Kb", [{"data_id": "k1", "grants": [_user(owner, "OWNER"), _user(chen)]}])
    types = {t["code"]: t["id"] for t in (await c.get("/api/v1/data-types")).json()}
    r = await c.post(
        f"/api/v1/data-types/{types['Agent']}/acl",
        {"level": "OWNER", "subjects": [{"type": "user", "id": boss}]},
    )
    assert r.status_code == 201, r.text
    assert (await c.post(f"/api/v1/users/{gone}/disable", {})).status_code == 200

    ids = ["a1", "a2", "a3", "not-registered"]
    for uid in (owner, chen, boss, gone):
        levels = await _post(
            c,
            "/data-permissions/check/batch",
            {"data_code": "Agent", "data_ids": ids, "user_id": uid},
        )
        single = {}
        for i in ids:
            r = await c.http.get(
                "/open/v1/data-permissions/check",
                params={"data_code": "Agent", "data_id": i, "user_id": uid},
                headers=H,
            )
            single[i] = r.json()["permission"]
        assert levels == {"levels": single}
        kinds = await _post(
            c,
            "/data-permissions/type/batch",
            {"data_codes": ["Agent", "Kb", "NotYet"], "user_id": uid},
        )
        assert kinds["levels"]["Agent"] == ("OWNER" if uid == boss else "NONE")
        assert kinds["levels"]["Kb"] == kinds["levels"]["NotYet"] == "NONE"

    got = await _post(
        c,
        "/data-permissions/accessible/batch",
        {"data_codes": ["Agent", "Kb"], "user_ids": [chen, boss, gone, str(uuid4())]},
    )
    assert got["users"][chen] == {
        "Agent": {"items": {"a1": "WRITE", "a3": "READ"}, "type_permission": "NONE"},
        "Kb": {"items": {"k1": "READ"}, "type_permission": "NONE"},
    }
    assert got["users"][boss]["Agent"] == {"items": {}, "type_permission": "OWNER"}
    assert got["users"][gone]["Agent"] == {"items": {}, "type_permission": "NONE"}
    assert len(got["users"]) == 3
    only = await _post(
        c,
        "/data-permissions/accessible/batch",
        {"data_codes": ["Agent"], "user_ids": [chen], "min": "WRITE"},
    )
    assert only["users"][chen]["Agent"]["items"] == {"a1": "WRITE"}

    acl = (await _post(c, "/data-permissions/acl/batch", {"data_code": "Agent", "data_ids": ids}))[
        "items"
    ]
    one = await c.http.get(
        "/open/v1/data-permissions/acl", params={"data_code": "Agent", "data_id": "a1"}, headers=H
    )
    assert acl["a1"] == one.json() and len(acl["a1"]) == 2
    assert acl["not-registered"] == []

    people = await _post(c, "/users/batch", {"ids": [chen, gone, str(uuid4())]})
    assert {p["account"]: p["status"] for p in people} == {"chen.yun": "active", "gone": "disabled"}
    r = await c.http.post(
        "/open/v1/users/batch", json={"ids": [str(uuid4()) for _ in range(501)]}, headers=H
    )
    assert r.status_code == 422
    await make_app("TeamFlow", "teamflow")
    r = await c.http.post(
        "/open/v1/data-permissions/type/batch",
        json={"data_codes": ["Agent"], "user_id": chen},
        headers={"X-Caller-App": "teamflow"},
    )
    assert r.json()["code"] == "DATA_TYPE_NOT_OWNED"
    await c.close()


async def test_batch_writes_all_or_nothing() -> None:
    c = await admin_client()
    root = await root_id(c)
    a, _ = await make_user(c, "aaa", root)
    b, _ = await make_user(c, "bbb", root)
    await _app("Agent")

    async def acls(*ids: str) -> dict[str, list[dict[str, Any]]]:
        body = {"data_code": "Agent", "data_ids": list(ids)}
        return (await _post(c, "/data-permissions/acl/batch", body))["items"]

    r = await c.http.post(
        "/open/v1/data-permissions/objects/batch",
        json={
            "data_code": "Agent",
            "objects": [
                {"data_id": "x1", "grants": [_user(a, "OWNER")]},
                {"data_id": "x2", "grants": [_user(b)]},
            ],
        },
        headers=H,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    assert await acls("x1", "x2") == {"x1": [], "x2": []}

    r = await _write(
        c, "Agent", [{"data_id": i, "grants": [_user(a, "OWNER")]} for i in ("x1", "x2", "x3")]
    )
    assert r["added"] == 3 and [i["created"] for i in r["items"]] == [True] * 3
    more = [{"data_id": i, "grants": [_user(b)]} for i in ("x1", "x2")]
    r = await c.http.post(
        "/open/v1/data-permissions/objects/batch",
        json={"data_code": "Agent", "objects": more, "operator_id": b},
        headers=H,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    r = await _write(
        c,
        "Agent",
        [*more, {"data_id": "x4", "grants": [_user(a, "OWNER"), _user(b)]}],
        operator_id=a,
    )
    assert r["added"] == 4

    rows = await acls("x1", "x2", "x3")
    of_b = [e["id"] for i in ("x1", "x2") for e in rows[i] if e["subject"]["id"] == b]
    owner_x3 = rows["x3"][0]["id"]
    r = await c.http.post(
        "/open/v1/data-permissions/acl/revoke",
        json={"acl_ids": [*of_b, owner_x3], "operator_id": a},
        headers=H,
    )
    assert r.json()["code"] == "LAST_DATA_OWNER"
    assert len((await acls("x1"))["x1"]) == 2
    body = {"acl_ids": [*of_b, str(uuid4())], "operator_id": a}
    assert await _post(c, "/data-permissions/acl/revoke", body) == {"revoked": 2}
    assert await _post(c, "/data-permissions/acl/revoke", body) == {"revoked": 0}

    gone = await _post(
        c,
        "/data-permissions/objects/delete",
        {"data_code": "Agent", "data_ids": ["x1", "x2", "x4", "never"]},
    )
    assert gone == {"deleted_acls": 4}
    assert {k: len(v) for k, v in (await acls("x1", "x3", "x4")).items()} == {
        "x1": 0,
        "x3": 1,
        "x4": 0,
    }
    await c.close()


async def _seed(owner: str, n: int, code: str, *, start: int = 0) -> None:
    async with get_sessionmaker()() as s:
        with platform_scope(s):
            user = (await s.scalars(select(User).where(User.uuid == UUID(owner)))).one()
        set_tenant(s, user.tenant_uuid)
        dt = (await s.scalars(select(DataType).where(DataType.code == code))).one()
        dept = (await s.scalars(select(Dept).where(Dept.parent_uuid.is_(None)))).one()
        objs = [
            DataObject(uuid=uuid4(), data_type_uuid=dt.uuid, data_id=f"d{start + i:04d}")
            for i in range(n)
        ]
        s.add_all(objs)
        await s.flush()
        for o in objs:
            base = {"data_object_uuid": o.uuid, "source": "api"}
            s.add(DataAcl(**base, level=3, subject_type="user", user_uuid=user.uuid))
            s.add(
                DataAcl(**base, level=1, subject_type="dept", dept_uuid=dept.uuid, include_sub=True)
            )
        await s.commit()


async def test_accessible_page_of_500_is_not_cut_to_200() -> None:
    c = await admin_client()
    owner, _ = await make_user(c, "owner", await root_id(c))
    await _app("Agent")
    await _seed(owner, 450, "Agent")
    r = await c.http.get(
        "/open/v1/data-permissions/accessible",
        params={"data_code": "Agent", "user_id": owner, "size": 500},
        headers=H,
    )
    assert r.json()["total"] == 450 and len(r.json()["items"]) == 450
    r = (await c.get(f"/api/v1/users/{owner}/data", params={"size": 20})).json()
    assert r["total"] == 450 and len(r["items"]) == 20 and r["items"][0]["level"] == "OWNER"
    await c.close()


async def test_query_count_does_not_grow_with_rows() -> None:
    c = await admin_client()
    root = await root_id(c)
    admin = (await c.get("/api/v1/auth/me")).json()["user"]["id"]
    app_id = await _app("Agent")

    async def grow(tag: str, n: int, start: int) -> None:
        ops = OpsClient()
        roles = []
        for i in range(n):
            u, _ = await make_user(c, f"user.{tag}{i}", root)
            dept = await make_dept(c, root, f"部门{tag}{i}")
            role = {"name": f"角色{tag}{i}", "code": f"R_{tag}{i}".upper()}
            r = await ops.post(f"/ops/v1/apps/{app_id}/roles", role)
            roles.append(r.json()["id"])
            r = await c.post(
                "/api/v1/positions",
                {"code": f"P_{tag}{i}".upper(), "name": f"岗位{tag}{i}", "role_ids": [roles[-1]]},
            )
            assert r.status_code == 201, r.text
            for kind, target in (("position", r.json()["id"]), ("role", roles[-1])):
                r = await c.post(
                    "/api/v1/grants",
                    {
                        "kind": kind,
                        "target_ids": [target],
                        "subjects": [
                            {"type": "user", "id": u},
                            {"type": "user", "id": admin},
                            {"type": "dept", "id": dept},
                        ],
                    },
                )
                assert r.status_code == 201, r.text
        await ops.close()
        await _seed(admin, n, "Agent", start=start)

    pages = [
        "/api/v1/data?scope=all",
        "/api/v1/data-type-acl",
        "/api/v1/positions",
        "/api/v1/grants",
        "/api/v1/apps",
        "/api/v1/roles",
        f"/api/v1/apps/{app_id}/roles",
        "/api/v1/users",
        f"/api/v1/depts/{root}/members",
        f"/api/v1/users/{admin}",
        f"/api/v1/users/{admin}/apps",
        f"/api/v1/users/{admin}/effective",
        f"/api/v1/users/{admin}/data",
        f"/open/v1/users/{admin}/authz",
    ]

    async def measure() -> dict[str, tuple[int, int]]:
        out = {}
        for p in pages:
            with queries() as seen:
                r = await c.http.get(p, headers=H if p.startswith("/open") else None)
            assert r.status_code == 200, r.text
            out[p] = (len(seen), len(r.content))
        return out

    await grow("a", 1, 0)
    before = await measure()
    await grow("b", 3, 100)
    after = await measure()
    assert {p: n for p, (n, _) in after.items()} == {p: n for p, (n, _) in before.items()}
    assert all(after[p][1] > before[p][1] for p in pages if p not in _fixed(app_id, admin))
    await c.close()


def _fixed(app_id: str, admin: str) -> set[str]:
    return {"/api/v1/data-type-acl", "/api/v1/apps", f"/api/v1/users/{admin}/apps"}


async def test_phones_only_for_listed_apps() -> None:
    c = await admin_client()
    root = await root_id(c)
    chen, _ = await make_user(c, "chen.yun", root)
    zhao, _ = await make_user(c, "zhao", root)
    gone, _ = await make_user(c, "gone", root)
    async with get_sessionmaker()() as s, s.begin():
        with platform_scope(s):
            people = {str(u.uuid): u for u in await s.scalars(select(User))}
        set_tenant(s, people[chen].tenant_uuid)
        people[chen].phone = "13800000001"
        people[gone].phone, people[gone].status = "13800000002", "disabled"
    await make_app("Atlas", "atlas")
    await make_app("消息服务", "message")
    body = {"ids": [chen, zhao, gone, str(uuid4())]}
    r = await c.http.post("/open/v1/users/phones", json=body, headers=H)
    assert (r.status_code, r.json()["code"]) == (403, "PHONE_NOT_ALLOWED")
    r = await c.http.post("/open/v1/users/phones", json=body, headers={"X-Caller-App": "message"})
    assert {p["id"]: p["phone"] for p in r.json()} == {chen: "13800000001", zhao: None}
    await c.close()
