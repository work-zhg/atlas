from __future__ import annotations

import httpx
from uc_testkit import (
    Client,
    OpsClient,
    admin_client,
    make_app,
    make_dept,
    make_user,
    role_id,
    root_id,
)


async def _setup_app(c: OpsClient) -> tuple[str, str, str]:
    r = await make_app("AI TeamFlow", icon="🧩")
    app_id, secret = r["app"]["id"], r["app_secret"]
    ops = [
        (
            await c.post(
                f"/ops/v1/apps/{app_id}/operations", {"module": "流程", "code": code, "name": code}
            )
        ).json()["id"]
        for code in ("process:view", "process:start")
    ]
    work = (
        await c.post(
            f"/ops/v1/apps/{app_id}/menus", {"type": "dir", "code": "work", "name": "工作"}
        )
    ).json()["id"]
    await c.post(
        f"/ops/v1/apps/{app_id}/menus",
        {
            "type": "menu",
            "code": "process",
            "name": "我的流程",
            "path": "/processes",
            "is_public": True,
            "parent_id": work,
        },
    )
    team = (
        await c.post(
            f"/ops/v1/apps/{app_id}/menus",
            {"type": "menu", "code": "team", "name": "团队", "path": "/teams", "parent_id": work},
        )
    ).json()["id"]
    role = (
        await c.post(f"/ops/v1/apps/{app_id}/roles", {"name": "流程成员", "code": "TF_MEMBER"})
    ).json()["id"]
    assert (await c.put(f"/ops/v1/roles/{role}/operations", {"ids": ops})).status_code == 200
    assert (await c.put(f"/ops/v1/roles/{role}/menus", {"ids": [team]})).status_code == 200
    return app_id, role, secret


async def _token(c: OpsClient, app_id: str, secret: str) -> dict[str, str]:
    r = await c.patch(f"/ops/v1/apps/{app_id}", {"code": "tf"})
    assert r.status_code == 200, r.text
    return {"X-Caller-App": "tf"}


async def test_builtin_app_readonly_and_cross_app_rejected() -> None:
    c = await admin_client()
    ops = OpsClient()
    apps = (await ops.get("/ops/v1/apps")).json()
    uc = next(a for a in apps if a["is_builtin"])
    r = await ops.post(
        f"/ops/v1/apps/{uc['id']}/operations", {"module": "x", "code": "x:y", "name": "x"}
    )
    assert r.json()["code"] == "BUILTIN_READONLY"
    r = await ops.post(f"/ops/v1/apps/{uc['id']}/disable")
    assert r.json()["code"] == "BUILTIN_READONLY"
    super_role = await role_id(c, "UC_SUPER")
    for client, prefix in ((c, "/api/v1"), (ops, "/ops/v1")):
        r = await client.put(f"{prefix}/roles/{super_role}/operations", {"ids": []})
        assert r.json()["code"] == "BUILTIN_READONLY"
    app_id, role, _ = await _setup_app(ops)
    r = await c.put(f"/api/v1/roles/{role}/operations", {"ids": []})
    assert r.json()["code"] == "SHARED_ROLE_READONLY"
    uc_op = (await ops.get(f"/ops/v1/apps/{uc['id']}/operations")).json()[0]["id"]
    r = await ops.put(f"/ops/v1/roles/{role}/operations", {"ids": [uc_op]})
    assert r.json()["code"] == "CROSS_APP_REFERENCE"
    r = await ops.post(
        f"/ops/v1/apps/{app_id}/operations", {"module": "x", "code": "BadCode", "name": "x"}
    )
    assert r.json()["code"] == "OP_CODE_INVALID"
    assert (await c.post("/api/v1/apps", {"name": "x"})).status_code == 405
    r = await c.post(
        f"/api/v1/apps/{app_id}/operations", {"module": "x", "code": "x:y", "name": "x"}
    )
    assert r.status_code == 405
    await ops.close()
    await c.close()


async def test_grant_inheritance_and_snapshot() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    trade = await make_dept(c, rd, "交易中台")
    he, _ = await make_user(c, "he.chao", trade)
    ops = OpsClient()
    app_id, role, secret = await _setup_app(ops)
    h = await _token(ops, app_id, secret)

    snap = (await c.http.get(f"/open/v1/users/{he}/authz", headers=h)).json()
    assert snap["can_access"] is True
    assert snap["permissions"] == []
    assert snap["menus"] == [
        {
            "name": "工作",
            "icon": None,
            "children": [
                {"code": "process", "name": "我的流程", "icon": None, "path": "/processes"}
            ],
        }
    ]

    r = await c.post(
        "/api/v1/grants",
        {
            "kind": "role",
            "target_ids": [role],
            "subjects": [{"type": "dept", "id": rd}],
            "include_sub": False,
        },
    )
    assert r.json() == {"added": 1, "updated": 0}
    assert (await c.http.get(f"/open/v1/users/{he}/authz", headers=h)).json()["permissions"] == []
    r = await c.post(
        "/api/v1/grants",
        {
            "kind": "role",
            "target_ids": [role],
            "subjects": [{"type": "dept", "id": rd}],
            "include_sub": True,
        },
    )
    assert r.json() == {"added": 0, "updated": 1}
    snap = (await c.http.get(f"/open/v1/users/{he}/authz", headers=h)).json()
    assert snap["roles"] == ["TF_MEMBER"] and snap["permissions"] == [
        "process:start",
        "process:view",
    ]
    assert [m["code"] for m in snap["menus"][0]["children"]] == ["process", "team"]
    r = await c.http.post(
        "/open/v1/authz/check", json={"user_id": he, "permission": "process:start"}, headers=h
    )
    assert r.json()["allowed"] is True

    sg = (await c.get(f"/api/v1/subjects/user/{he}/grants")).json()
    assert sg["own"] == [] and sg["inherited"][0]["subject"]["name"] == "研发中心"
    holders = (await c.get(f"/api/v1/roles/{role}/holders")).json()
    assert holders["total"] == len(holders["items"])
    assert holders["items"][0]["sources"] == ["部门：研发中心（含下级）"]

    await ops.post(f"/ops/v1/apps/{app_id}/disable")
    assert (await c.http.get(f"/open/v1/users/{he}/authz", headers=h)).status_code == 403
    await ops.close()
    await c.close()


async def test_positions_default_roles_and_super_guard() -> None:
    c = await admin_client()
    root = await root_id(c)
    li, temp = await make_user(c, "li.gong", root)
    admin_role = await role_id(c, "UC_USER_ADMIN")
    super_role = await role_id(c, "UC_SUPER")
    r = await c.post(
        "/api/v1/positions", {"code": "HR_LEAD", "name": "HR 负责人", "role_ids": [admin_role]}
    )
    pos = r.json()["id"]
    await c.post(
        "/api/v1/grants",
        {"kind": "position", "target_ids": [pos], "subjects": [{"type": "user", "id": li}]},
    )
    u = Client()
    await u.login_and_activate("li.gong", temp)
    me = (await u.get("/api/v1/auth/me")).json()
    assert "user:create" in me["permissions"] and "app:manage" not in me["permissions"]
    assert (await c.get(f"/api/v1/users/{li}")).json()["positions"] == ["HR 负责人"]
    r = await c.delete(f"/api/v1/positions/{pos}")
    assert r.json()["code"] == "POSITION_IN_USE"

    grants = (await c.get("/api/v1/grants", params={"kind": "role"})).json()["items"]
    super_grant = next(g for g in grants if g["target"]["id"] == super_role)
    r = await c.delete(f"/api/v1/grants/{super_grant['id']}")
    assert r.json()["code"] == "LAST_SUPER_ADMIN"
    await c.post(
        "/api/v1/grants",
        {"kind": "role", "target_ids": [super_role], "subjects": [{"type": "user", "id": li}]},
    )
    assert (await c.delete(f"/api/v1/grants/{super_grant['id']}")).status_code == 200
    assert (await u.post(f"/api/v1/users/{li}/disable", {})).json()["code"] == "CANNOT_DISABLE_SELF"
    await c.close()
    await u.close()


async def test_user_admin_cannot_become_or_take_over_super_admin() -> None:
    boss = await admin_client()
    root = await root_id(boss)
    li, temp = await make_user(boss, "li.gong", root)
    admin_role, super_role = await role_id(boss, "UC_USER_ADMIN"), await role_id(boss, "UC_SUPER")
    auditor = await role_id(boss, "UC_AUDITOR")

    def to(kind: str, target: str, subject: str, sid: str) -> dict:
        return {"kind": kind, "target_ids": [target], "subjects": [{"type": subject, "id": sid}]}

    await boss.post("/api/v1/grants", to("role", admin_role, "user", li))
    u = Client()
    await u.login_and_activate("li.gong", temp)
    admin = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]

    async def refused(r: httpx.Response) -> None:
        assert (r.status_code, r.json()["code"]) == (403, "SUPER_ADMIN_ONLY"), r.text

    await refused(await u.post("/api/v1/grants", to("role", super_role, "user", li)))
    await refused(await u.post("/api/v1/grants", to("role", super_role, "dept", root)))
    body = {"code": "OPS_LEAD", "name": "运维负责人", "role_ids": [auditor]}
    pos = (await u.post("/api/v1/positions", body)).json()["id"]
    assert (await u.post("/api/v1/grants", to("position", pos, "user", li))).status_code == 201
    await refused(await u.patch(f"/api/v1/positions/{pos}", {"role_ids": [super_role]}))
    await refused(await u.post(f"/api/v1/users/{admin}/reset-password"))
    await refused(await u.post(f"/api/v1/users/{admin}/disable", {}))
    vip = await make_dept(boss, root, "平台组")
    r = await boss.post("/api/v1/grants", to("role", super_role, "dept", vip))
    assert r.status_code == 201, r.text
    new = {"name": "新人", "account": "new.one", "email": "new@x.com", "dept_id": vip}
    await refused(await u.post("/api/v1/users", new))
    await refused(await u.patch(f"/api/v1/users/{li}", {"dept_id": vip}))
    assert "data:type_grant" not in (await u.get("/api/v1/auth/me")).json()["permissions"]
    wang, _ = await make_user(boss, "wang", root)
    assert (await u.post(f"/api/v1/users/{wang}/reset-password")).status_code == 200
    r = await boss.post("/api/v1/grants", to("role", super_role, "user", wang))
    assert r.status_code == 201, r.text
    assert (await boss.post(f"/api/v1/users/{wang}/reset-password")).status_code == 200
    await boss.close()
    await u.close()


async def test_open_api_users_everyone_and_disabled() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    other = await make_dept(c, root, "产品部")
    a, _ = await make_user(c, "a.dev", rd)
    await make_user(c, "b.pm", other)
    ops = OpsClient()
    app_id, _, secret = await _setup_app(ops)
    h = await _token(ops, app_id, secret)
    await ops.close()
    users = (await c.http.get("/open/v1/users", headers=h)).json()
    assert {"a.dev", "b.pm"} <= {u["account"] for u in users["items"]}
    info = (await c.http.get("/open/v1/users/by-account/a.dev", headers=h)).json()
    assert info["dept"]["path"] == "研发中心"
    await c.post(f"/api/v1/users/{a}/disable", {})
    snap = (await c.http.get(f"/open/v1/users/{a}/authz", headers=h)).json()
    assert snap["user"]["status"] == "disabled" and snap["can_access"] is False
    await c.close()


async def test_user_list_roles_positions_match_detail() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心-列表")
    sub = await make_dept(c, rd, "交易中台-列表")
    a, _ = await make_user(c, "list.a", sub)
    b, _ = await make_user(c, "list.b", rd)
    off, _ = await make_user(c, "list.off", sub)
    admin_role = await role_id(c, "UC_USER_ADMIN")
    org_role = await role_id(c, "UC_AUDITOR")
    pos = (
        await c.post(
            "/api/v1/positions", {"code": "LIST_LEAD", "name": "组长", "role_ids": [admin_role]}
        )
    ).json()["id"]
    grants = [
        {"kind": "position", "target_ids": [pos], "subjects": [{"type": "user", "id": a}]},
        {
            "kind": "role",
            "target_ids": [org_role],
            "subjects": [{"type": "dept", "id": rd}],
            "include_sub": True,
        },
    ]
    for g in grants:
        assert (await c.post("/api/v1/grants", g)).status_code == 201
    await c.post(f"/api/v1/users/{off}/disable", {"reason": "离职"})

    listed = (await c.get("/api/v1/users", params={"size": 200})).json()["items"]
    by_id = {u["id"]: u for u in listed}
    for uid in (a, b, off):
        one = (await c.get(f"/api/v1/users/{uid}")).json()
        assert by_id[uid]["uc_roles"] == one["uc_roles"], uid
        assert by_id[uid]["positions"] == one["positions"], uid
    assert by_id[a]["positions"] == ["组长"] and set(by_id[a]["uc_roles"]) >= {"用户管理员"}
    assert by_id[off]["uc_roles"] == []
    await c.close()


async def test_platform_apps_cannot_be_broken() -> None:
    ops = OpsClient()
    made = await make_app("消息服务", "message")
    app = made["app"]
    assert app["is_platform"] is True and app["is_builtin"] is False
    base = f"/ops/v1/apps/{app['id']}"
    op = (
        await ops.post(
            f"{base}/operations", {"code": "bot:create", "name": "建机器人", "module": "机器人"}
        )
    ).json()
    refused = [
        await ops.post(f"{base}/disable"),
        await ops.post(f"{base}/rotate-secret"),
        await ops.patch(base, {"code": "message2", "version": app["version"]}),
        await ops.delete(f"/ops/v1/operations/{op['id']}"),
    ]
    assert [(r.status_code, r.json()["code"]) for r in refused] == [
        (409, "PLATFORM_APP_READONLY")
    ] * 4
    renamed = await ops.patch(base, {"name": "消息", "code": "message", "version": app["version"]})
    assert renamed.status_code == 200, renamed.text
    outside = (await make_app("合同系统", "contract"))["app"]
    assert outside["is_platform"] is False
    assert (await ops.post(f"/ops/v1/apps/{outside['id']}/disable")).status_code == 200
    await ops.close()


async def test_role_list_counts_each_active_person_once() -> None:
    c, ops = await admin_client(), OpsClient()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    trade = await make_dept(c, rd, "交易中台")
    sales = await make_dept(c, root, "销售部")
    people = {
        name: (await make_user(c, name, dept))[0]
        for name, dept in [
            ("rd.one", rd),
            ("trade.one", trade),
            ("trade.two", trade),
            ("sales.one", sales),
            ("sales.two", sales),
        ]
    }
    app_id, role, _ = await _setup_app(ops)

    async def grant(kind: str, target: str, subject: str, uid: str, sub: bool = False) -> None:
        body = {
            "kind": kind,
            "target_ids": [target],
            "subjects": [{"type": subject, "id": uid}],
            "include_sub": sub,
        }
        assert (await c.post("/api/v1/grants", body)).status_code == 201

    async def count() -> int:
        rows = (await c.get(f"/api/v1/apps/{app_id}/roles")).json()
        return next(r["holder_count"] for r in rows if r["id"] == role)

    assert await count() == 0
    await grant("role", role, "dept", rd)
    assert await count() == 1, "不含下级"
    await grant("role", role, "user", people["trade.one"])
    await grant("role", role, "user", people["trade.two"])
    assert await count() == 3
    await grant("role", role, "dept", rd, sub=True)
    assert await count() == 3, "部门和单独授权都有的只算一次"
    position = (
        await c.post("/api/v1/positions", {"code": "LEAD", "name": "负责人", "role_ids": [role]})
    ).json()["id"]
    await grant("position", position, "user", people["sales.one"])
    await grant("position", position, "dept", trade)
    assert await count() == 4, "岗位带来的也算"
    assert (await c.post(f"/api/v1/users/{people['rd.one']}/disable", {})).status_code == 200
    assert await count() == 3, "停用的不算"
    await c.close()
    await ops.close()
