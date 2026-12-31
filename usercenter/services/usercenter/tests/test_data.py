from __future__ import annotations

from uc_testkit import Client, OpsClient, admin_client, make_app, make_dept, make_user, root_id


async def _atlas(c: Client) -> tuple[str, dict[str, str]]:
    app_id = (await make_app("Atlas", "atlas"))["app"]["id"]
    ops = OpsClient()
    r = await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": "Agent", "name": "智能体"})
    assert r.status_code == 201, r.text
    await ops.close()
    return app_id, {"X-Caller-App": "atlas"}


async def test_data_permission_flow() -> None:
    admin = await admin_client()
    root = await root_id(admin)
    rd = await make_dept(admin, root, "研发中心")
    infra = await make_dept(admin, rd, "技术中心")
    zhang, zt = await make_user(admin, "zhang.ming", root)
    chen, ct = await make_user(admin, "chen.yun", infra)
    _app_id, h = await _atlas(admin)

    write = {
        "data_code": "Agent",
        "data_id": "agt_1",
        "data_name": "代码评审助手",
        "subject_type": "USER",
    }
    r = await admin.http.post(
        "/open/v1/data-permissions",
        json={**write, "permission": "READ", "subject_id": zhang},
        headers=h,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    r = await admin.http.post(
        "/open/v1/data-permissions",
        json={**write, "permission": "OWNER", "subject_account": "zhang.ming"},
        headers=h,
    )
    assert r.status_code == 201 and r.json()["data_object_created"] is True
    r = await admin.http.post(
        "/open/v1/data-permissions",
        json={**write, "permission": "OWNER", "subject_id": chen},
        headers=h,
    )
    assert r.json()["code"] == "OWNER_REQUIRED"
    r = await admin.http.post(
        "/open/v1/data-permissions",
        json={
            **write,
            "permission": "READ",
            "subject_type": "DEPT",
            "subject_id": rd,
            "include_sub": True,
            "operator_id": zhang,
        },
        headers=h,
    )
    assert r.status_code == 201, r.text

    z = Client()
    await z.login_and_activate("zhang.ming", zt)
    mine = (await z.get("/api/v1/data", params={"scope": "mine"})).json()
    obj = mine["items"][0]["id"]
    assert mine["counts"]["mine"] == 1
    r = await z.post(
        f"/api/v1/data/{obj}/acl", {"level": "WRITE", "subjects": [{"type": "user", "id": chen}]}
    )
    assert r.status_code == 201, r.text
    chk = (
        await admin.http.get(
            "/open/v1/data-permissions/check",
            params={"data_code": "Agent", "data_id": "agt_1", "user_id": chen},
            headers=h,
        )
    ).json()
    assert chk["permission"] == "WRITE" and len(chk["sources"]) == 2
    acc = (
        await admin.http.get(
            "/open/v1/data-permissions/accessible",
            params={"data_code": "Agent", "user_id": chen, "min": "WRITE"},
            headers=h,
        )
    ).json()
    assert acc["items"] == [{"data_id": "agt_1", "permission": "WRITE"}]

    ch = Client()
    await ch.login_and_activate("chen.yun", ct)
    r = await ch.post(
        f"/api/v1/data/{obj}/acl", {"level": "OWNER", "subjects": [{"type": "user", "id": chen}]}
    )
    assert r.json()["code"] == "NOT_DATA_OWNER"
    assert (await admin.get(f"/api/v1/data/{obj}")).json()["is_owner"] is False
    assert (
        await admin.post(
            f"/api/v1/data/{obj}/acl", {"level": "READ", "subjects": [{"type": "user", "id": chen}]}
        )
    ).json()["code"] == "NOT_DATA_OWNER"

    detail = (await z.get(f"/api/v1/data/{obj}")).json()
    own_acl = next(a for a in detail["acl"] if a["level"] == "OWNER")
    assert (await z.delete(f"/api/v1/data-acl/{own_acl['id']}")).json()["code"] == "LAST_DATA_OWNER"
    assert (await z.patch(f"/api/v1/data-acl/{own_acl['id']}", {"level": "READ"})).json()[
        "code"
    ] == "LAST_DATA_OWNER"
    chen_acl = next(a for a in detail["acl"] if a["subject"]["id"] == chen)
    assert (
        await z.patch(f"/api/v1/data-acl/{chen_acl['id']}", {"level": "OWNER"})
    ).status_code == 200
    assert (
        await z.patch(f"/api/v1/data-acl/{own_acl['id']}", {"level": "READ"})
    ).status_code == 200

    r = await admin.http.delete(
        "/open/v1/data-permissions", params={"data_code": "Agent", "data_id": "agt_1"}, headers=h
    )
    assert r.json()["deleted_acls"] == 3
    for cl in (admin, z, ch):
        await cl.close()


async def test_data_code_isolated_per_app() -> None:
    admin = await admin_client()
    root = await root_id(admin)
    u, _ = await make_user(admin, "x.user", root)
    await _atlas(admin)
    await make_app("TeamFlow", "teamflow")
    r = await admin.http.post(
        "/open/v1/data-permissions",
        json={
            "data_code": "Agent",
            "data_id": "a1",
            "permission": "OWNER",
            "subject_type": "USER",
            "subject_id": u,
        },
        headers={"X-Caller-App": "teamflow"},
    )
    assert r.json()["code"] == "DATA_TYPE_NOT_OWNED"
    await admin.close()


async def test_named_apps_may_look_up_but_not_change_another_apps_data() -> None:
    admin = await admin_client()
    root = await root_id(admin)
    lin, _ = await make_user(admin, "lin.xi", root)
    ops = OpsClient()
    for code, name in (("dataplatform", "数据平台"), ("report", "报表"), ("wiki", "知识库")):
        await make_app(name, code)
    r = await ops.put(
        "/ops/v1/catalog/apps/dataplatform",
        {
            "name": "数据平台",
            "data_types": [{"code": "DataView", "name": "数据视图", "readers": ["report"]}],
        },
    )
    assert r.status_code == 200, r.text
    dts = (await ops.get(f"/ops/v1/apps/{r.json()['id']}/data-types")).json()
    assert [(d["code"], d["readers"]) for d in dts] == [("DataView", ["report"])]

    def as_app(code: str) -> dict[str, str]:
        return {"X-Caller-App": code}

    owned = {
        "data_code": "DataView",
        "data_id": "dws_model_usage_day",
        "data_name": "模型用量日汇总",
        "subject_type": "USER",
        "subject_id": lin,
        "permission": "OWNER",
    }
    refused = await admin.http.post(
        "/open/v1/data-permissions", json=owned, headers=as_app("report")
    )
    assert (refused.status_code, refused.json()["code"]) == (403, "DATA_TYPE_READ_ONLY")
    done = await admin.http.post(
        "/open/v1/data-permissions", json=owned, headers=as_app("dataplatform")
    )
    assert done.status_code == 201, done.text

    asked = {"data_code": "DataView", "data_id": "dws_model_usage_day", "user_id": lin}
    for code, status in (("dataplatform", 200), ("report", 200), ("wiki", 403)):
        r = await admin.http.get(
            "/open/v1/data-permissions/check", params=asked, headers=as_app(code)
        )
        assert r.status_code == status, (code, r.text)
    r = await admin.http.delete(
        "/open/v1/data", params={"data_code": "DataView", "data_id": "x"}, headers=as_app("report")
    )
    assert r.status_code in (403, 404, 405), r.text
    dt = dts[0]["id"]
    r = await ops.patch(f"/ops/v1/data-types/{dt}", {"readers": ["nope"]})
    assert (r.status_code, r.json()["code"]) == (422, "APP_NOT_FOUND")
    r = await ops.patch(f"/ops/v1/data-types/{dt}", {"readers": []})
    assert r.status_code == 200, r.text
    r = await admin.http.get(
        "/open/v1/data-permissions/check", params=asked, headers=as_app("report")
    )
    assert r.status_code == 403
    await ops.close()
