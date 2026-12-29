from __future__ import annotations

from uc_testkit import Client, OpsClient, admin_client, make_app, make_dept, make_user, root_id


async def _app(c: Client) -> tuple[str, dict[str, str]]:
    app_id = (await make_app("合同系统", "contract"))["app"]["id"]
    return app_id, {"X-Caller-App": "contract"}


async def test_open_api_identity_headers() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    app_id, h = await _app(c)
    assert (await c.http.get("/open/v1/depts/tree")).json()["code"] == "MISSING_CALLER_APP"
    r = await c.http.get("/open/v1/depts/tree", headers={"X-Caller-App": "nope"})
    assert r.status_code == 403 and r.json()["code"] == "APP_NOT_ALLOWED"
    r = await c.http.get("/open/v1/depts/tree", headers={"Authorization": "Bearer whatever"})
    assert r.status_code == 401
    assert (await c.http.get("/open/v1/depts/tree", headers=h)).status_code == 200
    tenant = (await c.get("/api/v1/auth/me")).json()["tenant"]["id"]
    r = await c.http.get(f"/open/v1/users/{zhang}", headers={**h, "X-Tenant-Id": tenant})
    assert r.status_code == 200 and r.json()["account"] == "zhang.ming"
    r = await c.http.get("/open/v1/depts/tree", headers={**h, "X-Tenant-Id": "not-a-uuid"})
    assert r.status_code == 400 and r.json()["code"] == "TENANT_NOT_FOUND"
    ops = OpsClient()
    assert (await ops.post(f"/ops/v1/apps/{app_id}/disable")).status_code == 200
    assert (await c.http.get("/open/v1/depts/tree", headers=h)).status_code == 403
    assert (await ops.post(f"/ops/v1/apps/{app_id}/enable")).status_code == 200
    r = await ops.post("/ops/v1/apps", {"name": "另一个", "code": "contract"})
    assert r.json()["code"] == "APP_CODE_EXISTS"
    r = await ops.post("/ops/v1/apps", {"name": "另一个", "code": "Bad Code"})
    assert r.json()["code"] == "APP_CODE_INVALID"
    await ops.close()
    await c.close()


async def test_batch_acl_holders_operator_type_owner_rename() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    li, _ = await make_user(c, "li.gong", rd)
    he, _ = await make_user(c, "he.chao", rd)
    wang, _ = await make_user(c, "wang.ce", root)
    app_id, h = await _app(c)
    ops = OpsClient()
    op = (
        await ops.post(
            f"/ops/v1/apps/{app_id}/operations",
            {"module": "团队", "code": "team:member", "name": "管理团队成员"},
        )
    ).json()["id"]
    r = await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": "Team", "name": "团队"})
    assert r.status_code == 201 and "admin_operation_code" not in r.json()
    team_type = r.json()["id"]

    base = {"data_code": "Team", "data_id": "t1", "data_name": "交易中台"}
    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            **base,
            "grants": [{"permission": "WRITE", "subject_type": "USER", "subject_id": he}],
        },
        headers=h,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            **base,
            "grants": [
                {"permission": "OWNER", "subject_type": "USER", "subject_account": "li.gong"},
                {
                    "permission": "WRITE",
                    "subject_type": "DEPT",
                    "subject_id": rd,
                    "include_sub": True,
                },
            ],
        },
        headers=h,
    )
    assert r.status_code == 201 and r.json()["added"] == 2, r.text
    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            **base,
            "grants": [{"permission": "WRITE", "subject_type": "USER", "subject_id": wang}],
        },
        headers=h,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"

    acl = (
        await c.http.get(
            "/open/v1/data-permissions/acl",
            params={"data_code": "Team", "data_id": "t1"},
            headers=h,
        )
    ).json()
    assert [a["permission"] for a in acl] == ["OWNER", "WRITE"]
    holders = (
        await c.http.get(
            "/open/v1/data-permissions/holders",
            params={"data_code": "Team", "data_id": "t1", "min": "WRITE"},
            headers=h,
        )
    ).json()
    assert {x["user"]["account"]: x["permission"] for x in holders} == {
        "li.gong": "OWNER",
        "he.chao": "WRITE",
    }

    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            **base,
            "operator_id": he,
            "grants": [{"permission": "OWNER", "subject_type": "USER", "subject_id": he}],
        },
        headers=h,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            **base,
            "operator_id": li,
            "grants": [{"permission": "OWNER", "subject_type": "USER", "subject_id": he}],
        },
        headers=h,
    )
    assert r.status_code == 201
    he_acl = next(
        a
        for a in (
            await c.http.get(
                "/open/v1/data-permissions/acl",
                params={"data_code": "Team", "data_id": "t1"},
                headers=h,
            )
        ).json()
        if a["subject"].get("account") == "he.chao"
    )
    r = await c.http.patch(
        f"/open/v1/data-permissions/acl/{he_acl['id']}",
        json={"operator_id": li, "permission": "WRITE"},
        headers=h,
    )
    assert r.status_code == 200
    r = await c.http.delete(
        f"/open/v1/data-permissions/acl/{he_acl['id']}", params={"operator_id": wang}, headers=h
    )
    assert r.json()["code"] == "NOT_DATA_OWNER"

    role = (
        await ops.post(
            f"/ops/v1/apps/{app_id}/roles", {"name": "团队管理员", "code": "TF_TEAM_ADMIN"}
        )
    ).json()["id"]
    await ops.put(f"/ops/v1/roles/{role}/operations", {"ids": [op]})
    await ops.close()
    await c.post(
        "/api/v1/grants",
        {"kind": "role", "target_ids": [role], "subjects": [{"type": "user", "id": wang}]},
    )
    r = await c.http.delete(
        f"/open/v1/data-permissions/acl/{he_acl['id']}", params={"operator_id": wang}, headers=h
    )
    assert r.json()["code"] == "NOT_DATA_OWNER"

    r = await c.post(
        f"/api/v1/data-types/{team_type}/acl",
        {"level": "OWNER", "subjects": [{"type": "user", "id": wang}]},
    )
    assert r.status_code == 201, r.text
    lv = (
        await c.http.get(
            "/open/v1/data-permissions/type",
            params={"data_code": "Team", "user_id": wang},
            headers=h,
        )
    ).json()
    assert lv["permission"] == "OWNER" and lv["sources"][0]["scope"] == "data_type"
    chk = (
        await c.http.get(
            "/open/v1/data-permissions/check",
            params={"data_code": "Team", "data_id": "t1", "user_id": wang},
            headers=h,
        )
    ).json()
    assert chk["permission"] == "OWNER"
    acc = (
        await c.http.get(
            "/open/v1/data-permissions/accessible",
            params={"data_code": "Team", "user_id": wang, "min": "WRITE"},
            headers=h,
        )
    ).json()
    assert acc["type_permission"] == "OWNER" and [i["data_id"] for i in acc["items"]] == ["t1"]
    holders = (
        await c.http.get(
            "/open/v1/data-permissions/holders",
            params={"data_code": "Team", "data_id": "t1", "min": "READ"},
            headers=h,
        )
    ).json()
    assert "wang.ce" not in {x["user"]["account"] for x in holders}, "编码级授权不是这条数据的成员"
    rosters = (
        await c.http.post(
            "/open/v1/data-permissions/rosters/batch",
            json={"data_code": "Team", "data_ids": ["t1", "没登记过"]},
            headers=h,
        )
    ).json()["rosters"]
    assert set(rosters) == {"t1"}, "没登记过的不返回，和没有人分开"
    assert rosters["t1"] == {x["user"]["id"]: x["permission"] for x in holders} | {wang: "OWNER"}
    r = await c.http.delete(
        f"/open/v1/data-permissions/acl/{he_acl['id']}", params={"operator_id": wang}, headers=h
    )
    assert r.status_code == 200, r.text

    r = await c.http.patch(
        "/open/v1/data-objects",
        json={"data_code": "Team", "data_id": "t1", "data_name": "交易中台（新）"},
        headers=h,
    )
    assert r.status_code == 200
    data = (await c.get("/api/v1/data", params={"scope": "all"})).json()["items"]
    assert data[0]["data_name"] == "交易中台（新）"
    await c.close()


async def test_type_acl_is_managed_in_the_data_domain() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    sub = await make_dept(c, rd, "交易组")
    li, _ = await make_user(c, "li.gong", sub)
    wang, wang_temp = await make_user(c, "wang.ce", root)
    app_id, h = await _app(c)
    ops = OpsClient()
    r = await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": "Team", "name": "团队"})
    await ops.close()
    dt = r.json()

    async def level(uid: str) -> str:
        r = await c.http.get(
            "/open/v1/data-permissions/type",
            params={"data_code": "Team", "user_id": uid},
            headers=h,
        )
        return r.json()["permission"]

    r = await c.post(
        f"/api/v1/data-types/{dt['id']}/acl",
        {"level": "READ", "subjects": [{"type": "dept", "id": rd}], "include_sub": True},
    )
    assert r.status_code == 201
    assert await level(li) == "READ" and await level(wang) == "NONE"

    u = Client()
    await u.login_and_activate("wang.ce", wang_temp)
    r = await u.post(
        f"/api/v1/data-types/{dt['id']}/acl",
        {"level": "OWNER", "subjects": [{"type": "user", "id": wang}]},
    )
    assert r.json()["code"] == "NOT_DATA_TYPE_OWNER"

    await c.post(
        f"/api/v1/data-types/{dt['id']}/acl",
        {"level": "OWNER", "subjects": [{"type": "user", "id": wang}]},
    )
    view = (await u.get(f"/api/v1/data-types/{dt['id']}/acl")).json()
    assert view["my_level"] == "OWNER" and view["can_manage"] is True
    dept_row = next(a for a in view["acl"] if a["subject"]["type"] == "DEPT")
    r = await u.patch(f"/api/v1/data-type-acl/{dept_row['id']}", {"level": "WRITE"})
    assert r.status_code == 200, r.text
    assert await level(li) == "WRITE"
    r = await u.delete(f"/api/v1/data-type-acl/{dept_row['id']}")
    assert r.status_code == 200
    assert await level(li) == "NONE"
    await c.close()
    await u.close()
