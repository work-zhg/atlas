from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_usercenter.db.models import GitAccount, User
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.kernel.tenancy import platform_scope
from sqlalchemy import select, update
from uc_testkit import (
    Client,
    OpsClient,
    admin_client,
    make_app,
    make_dept,
    make_tenant,
    make_user,
    role_id,
    root_id,
)

H = {"X-Caller-App": "atlas"}


async def _app(c: Client, name: str = "Atlas", code: str = "atlas") -> str:
    app_id = (await make_app(name, code))["app"]["id"]
    return app_id


async def _create(c: Client, ref: str, owner: str, name: str = "🤖 HR 助手", **h: str) -> Any:
    return await c.http.post(
        "/open/v1/digital-employees",
        json={"external_ref": ref, "name": name, "owner_id": owner},
        headers={**H, **h},
    )


async def test_create_is_idempotent_and_outside_org_tree() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    zhang, _ = await make_user(c, "zhang.ming", rd)
    await _app(c)

    r = await _create(c, "agent-1", zhang)
    assert r.status_code == 201, r.text
    de = r.json()
    assert de["user_type"] == "digital" and de["account"].startswith("dw-")
    assert len(de["account"]) == 13 and de["owner_id"] == zhang
    assert de["source_app"] == "atlas" and de["external_ref"] == "agent-1"
    again = await _create(c, "agent-1", zhang, name="改了名也一样")
    assert again.status_code == 200 and again.json()["id"] == de["id"]
    found = await c.http.get(
        "/open/v1/digital-employees", params={"external_ref": "agent-1"}, headers=H
    )
    assert found.json()["id"] == de["id"]
    long = await _create(c, "agent-2", zhang, name="🤖 " + "很长的名字" * 10)
    assert long.status_code == 201 and len(long.json()["name"]) == 32

    info = (await c.http.get(f"/open/v1/users/{de['id']}", headers=H)).json()
    assert info["user_type"] == "digital" and info["dept"] is None and info["manager"] is None
    assert info["email"] is None and info["owner_id"] == zhang

    members = (await c.get(f"/api/v1/depts/{root}/members", params={"include_sub": True})).json()
    assert de["id"] not in [u["id"] for u in members["items"]]
    picked = (await c.http.get("/open/v1/users", headers=H)).json()
    assert de["id"] not in [u["id"] for u in picked["items"]]
    both = (await c.http.get("/open/v1/users", params={"types": "human,digital"}, headers=H)).json()
    assert de["id"] in [u["id"] for u in both["items"]]
    mine = next(u for u in both["items"] if u["id"] == de["id"])
    assert mine["email"] is None and mine["owner_id"] == zhang
    owner = next(u for u in both["items"] if u["id"] == zhang)
    assert owner["owner_id"] is None and "email" in owner
    by_dept = (
        await c.http.get(
            "/open/v1/users", params={"types": "human,digital", "dept_id": root}, headers=H
        )
    ).json()
    assert de["id"] not in [u["id"] for u in by_dept["items"]]
    listed = (await c.get("/api/v1/users")).json()
    assert de["id"] not in [u["id"] for u in listed["items"]]
    digital = (await c.get("/api/v1/users", params={"type": "digital"})).json()
    row = next(u for u in digital["items"] if u["id"] == de["id"])
    assert row["status"] == "active" and row["owner"]["id"] == zhang
    assert row["source_app"]["code"] == "atlas" and row["dept_id"] is None
    d0 = (await c.get("/api/v1/directory/users", params={"q": "dw-"})).json()
    assert d0 == []
    d1 = (await c.get("/api/v1/directory/users", params={"q": "dw-", "digital": True})).json()
    assert {u["id"] for u in d1} >= {de["id"]} and d1[0]["user_type"] == "digital"
    await c.close()


async def test_owner_rules_and_only_source_app_writes() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    li, _ = await make_user(c, "li.hua", root)
    await _app(c)
    await _app(c, "AI TeamFlow", "teamflow")

    de = (await _create(c, "agent-1", zhang)).json()
    r = await _create(c, "agent-x", de["id"])
    assert r.json()["code"] == "OWNER_NOT_HUMAN"
    tf = {"X-Caller-App": "teamflow"}
    assert (
        await c.http.get(f"/open/v1/digital-employees/{de['id']}", headers=tf)
    ).status_code == 200
    r = await c.http.patch(f"/open/v1/digital-employees/{de['id']}", json={"name": "x"}, headers=tf)
    assert r.status_code == 403 and r.json()["code"] == "NOT_SOURCE_APP"
    r = await c.http.patch(
        f"/open/v1/digital-employees/{de['id']}",
        json={"name": "🤖 新名字", "owner_id": li},
        headers=H,
    )
    assert r.status_code == 200 and r.json()["name"] == "🤖 新名字" and r.json()["owner_id"] == li
    r = await c.http.post(f"/open/v1/digital-employees/{de['id']}/disable", headers=H)
    assert r.json()["status"] == "disabled"
    snap = (await c.http.get(f"/open/v1/users/{de['id']}/authz", headers=H)).json()
    assert snap["can_access"] is False
    r = await c.http.post(f"/open/v1/digital-employees/{de['id']}/enable", headers=H)
    assert r.json()["status"] == "active"
    r = await c.http.get(f"/open/v1/digital-employees/{zhang}", headers=H)
    assert r.status_code == 404
    await c.close()


async def test_cannot_login_and_console_is_readonly() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    await _app(c)
    de = (await _create(c, "agent-1", zhang)).json()

    anon = Client()
    r = await anon.login(de["account"], "whatever", tenant="default")
    assert r.status_code == 401
    await anon.close()
    for path in ("reset-password", "unlock"):
        r = await c.post(f"/api/v1/users/{de['id']}/{path}")
        assert r.json()["code"] == "DIGITAL_READONLY", path
    r = await c.patch(f"/api/v1/users/{de['id']}", {"name": "改"})
    assert r.json()["code"] == "DIGITAL_READONLY"
    assert (await c.post(f"/api/v1/users/{de['id']}/disable", {})).json()["status"] == "disabled"
    assert (await c.post(f"/api/v1/users/{de['id']}/enable")).json()["status"] == "active"
    r = await c.patch(f"/api/v1/depts/{root}", {"leader_id": de["id"]})
    assert r.json()["code"] == "DIGITAL_NOT_ALLOWED"
    r = await c.post(f"/api/v1/depts/{root}/members/move-in", {"user_ids": [de["id"]]})
    assert r.json()["code"] == "DIGITAL_NOT_ALLOWED"
    await c.close()


async def test_only_direct_grants_count() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    app_id = await _app(c)
    ops = OpsClient()
    op = (
        await ops.post(
            f"/ops/v1/apps/{app_id}/operations",
            {"module": "知识库", "code": "kb:create", "name": "建知识库"},
        )
    ).json()["id"]
    role = (
        await ops.post(
            f"/ops/v1/apps/{app_id}/roles", {"name": "知识库建设者", "code": "KB_BUILDER"}
        )
    ).json()["id"]
    await ops.put(f"/ops/v1/roles/{role}/operations", {"ids": [op]})
    await ops.close()
    de = (await _create(c, "agent-1", zhang)).json()

    async def perms(uid: str) -> list[str]:
        return (await c.http.get(f"/open/v1/users/{uid}/authz", headers=H)).json()["permissions"]

    r = await c.post(
        "/api/v1/grants",
        {
            "kind": "role",
            "target_ids": [role],
            "subjects": [{"type": "dept", "id": root}],
            "include_sub": True,
        },
    )
    assert r.status_code == 201, r.text
    assert "kb:create" in await perms(zhang)
    assert await perms(de["id"]) == []
    r = await c.post(
        "/api/v1/grants",
        {"kind": "role", "target_ids": [role], "subjects": [{"type": "user", "id": de["id"]}]},
    )
    assert r.status_code == 201, r.text
    assert await perms(de["id"]) == ["kb:create"]
    own = (await c.get(f"/api/v1/subjects/user/{de['id']}/grants")).json()
    assert len(own["own"]) == 1 and own["inherited"] == []

    super_role = await role_id(c, "UC_SUPER")
    r = await c.post(
        "/api/v1/grants",
        {
            "kind": "role",
            "target_ids": [super_role],
            "subjects": [{"type": "user", "id": de["id"]}],
        },
    )
    assert r.json()["code"] == "DIGITAL_NOT_ALLOWED"
    pos = (
        await c.post(
            "/api/v1/positions",
            {"code": "UC_ADMIN_POS", "name": "管理岗", "role_ids": [super_role]},
        )
    ).json()["id"]
    r = await c.post(
        "/api/v1/grants",
        {"kind": "position", "target_ids": [pos], "subjects": [{"type": "user", "id": de["id"]}]},
    )
    assert r.json()["code"] == "DIGITAL_NOT_ALLOWED"
    await c.close()


async def test_data_permissions() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    app_id = await _app(c)
    ops = OpsClient()
    dt = (
        await ops.post(
            f"/ops/v1/apps/{app_id}/data-types", {"code": "AtlasKnowledgeBase", "name": "知识库"}
        )
    ).json()
    await ops.close()
    de = (await _create(c, "agent-1", zhang)).json()

    async def check(uid: str) -> str:
        r = await c.http.get(
            "/open/v1/data-permissions/check",
            params={"data_code": "AtlasKnowledgeBase", "data_id": "kb-1", "user_id": uid},
            headers=H,
        )
        return r.json()["permission"]

    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            "data_code": "AtlasKnowledgeBase",
            "data_id": "kb-1",
            "data_name": "HR 制度库",
            "grants": [
                {"permission": "OWNER", "subject_type": "USER", "subject_id": zhang},
                {
                    "permission": "READ",
                    "subject_type": "DEPT",
                    "subject_id": root,
                    "include_sub": True,
                },
            ],
        },
        headers=H,
    )
    assert r.status_code == 201, r.text
    assert await check(zhang) == "OWNER" and await check(de["id"]) == "NONE"
    r = await c.http.post(
        "/open/v1/data-permissions",
        json={
            "data_code": "AtlasKnowledgeBase",
            "data_id": "kb-1",
            "permission": "READ",
            "subject_type": "USER",
            "subject_id": de["id"],
            "operator_id": zhang,
        },
        headers=H,
    )
    assert r.status_code == 201, r.text
    assert await check(de["id"]) == "READ"
    acc = (
        await c.http.get(
            "/open/v1/data-permissions/accessible",
            params={"data_code": "AtlasKnowledgeBase", "user_id": de["id"]},
            headers=H,
        )
    ).json()
    assert [i["data_id"] for i in acc["items"]] == ["kb-1"]
    obj = (await c.get("/api/v1/data", params={"scope": "all", "q": "HR"})).json()["items"][0]["id"]
    holders = (await c.get(f"/api/v1/data/{obj}/holders")).json()
    assert any(h["user"]["id"] == de["id"] for h in holders["items"])
    first, second = [
        (await c.get(f"/api/v1/data/{obj}/holders", params={"page": n, "size": 1})).json()
        for n in (1, 2)
    ]
    assert first["total"] == second["total"] == holders["total"] >= 2
    assert [first["items"][0], second["items"][0]] == holders["items"][:2]

    r = await c.post(
        f"/api/v1/data-types/{dt['id']}/acl",
        {"level": "OWNER", "subjects": [{"type": "user", "id": de["id"]}]},
    )
    assert r.json()["code"] == "DIGITAL_NOT_ALLOWED"
    await c.close()


async def test_not_counted_in_quota() -> None:
    c = await admin_client()
    root = await root_id(c)
    zhang, _ = await make_user(c, "zhang.ming", root)
    await _app(c)
    me = (await c.get("/api/v1/auth/me")).json()
    tenant = me["tenant"]["id"]
    ops = OpsClient()
    r = await ops.patch(f"/ops/v1/tenants/{tenant}", {"max_users": 2})
    assert r.status_code == 200, r.text
    assert (await _create(c, "agent-1", zhang)).status_code == 201
    r = await c.post(
        "/api/v1/users",
        {"name": "新人", "account": "xin.ren", "email": "x@xinghai.com", "dept_id": root},
    )
    assert r.json()["code"] == "TENANT_QUOTA_EXCEEDED"
    assert (await ops.get(f"/ops/v1/tenants/{tenant}")).json()["users"] == 2
    await ops.close()
    await c.close()


KEYS = {"X-Caller-App": "mcp-gateway"}


async def _data_type(app_id: str, code: str) -> None:
    ops = OpsClient()
    r = await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": code, "name": code})
    assert r.status_code == 201, r.text
    await ops.close()


async def _share(
    c: Client, app: dict[str, str], code: str, data_id: str, owner: str, reader: str
) -> None:
    r = await c.http.post(
        "/open/v1/data-permissions/batch",
        json={
            "data_code": code,
            "data_id": data_id,
            "data_name": f"{data_id} 的名字",
            "grants": [
                {"permission": "OWNER", "subject_type": "USER", "subject_id": owner},
                {"permission": "READ", "subject_type": "USER", "subject_id": reader},
            ],
        },
        headers=app,
    )
    assert r.status_code == 201, r.text


async def _stand_in(c: Client, ref: str, owner: str, **headers: str) -> dict[str, Any]:
    r = await c.http.post(
        "/open/v1/digital-employees",
        json={"external_ref": ref, "name": f"MCP Key · {ref}", "owner_id": owner},
        headers={**KEYS, **headers},
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def _git(uid: str, status: str | None) -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            user = (await session.scalars(select(User).where(User.uuid == UUID(uid)))).one()
            session.add(GitAccount(user_uuid=user.uuid, tenant_uuid=user.tenant_uuid))
            await session.flush()
            await session.execute(
                update(GitAccount).where(GitAccount.user_uuid == user.uuid).values(status=status)
            )
            await session.commit()


async def test_source_app_reads_what_its_digital_employees_hold_even_if_the_company_is_off() -> (
    None
):
    c = await admin_client()
    zhang, _ = await make_user(c, "zhang.ming", await root_id(c))
    kb_app = await _app(c)
    mcp_app = await _app(c, "MCP 网关", "mcp-gateway")
    await _data_type(mcp_app, "McpServer")
    await _data_type(kb_app, "AtlasKnowledgeBase")
    agent = (await _create(c, "agent-1", zhang)).json()
    key = await _stand_in(c, "key:1", zhang)
    bare = await _stand_in(c, "key:2", zhang)
    await _share(c, KEYS, "McpServer", "crm", zhang, key["id"])
    await _share(c, H, "AtlasKnowledgeBase", "kb-1", zhang, key["id"])

    ops = OpsClient()
    other, boss = await make_tenant(ops, "nebula")
    boss_id = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]
    elsewhere = await _stand_in(c, "key:3", boss_id, **{"X-Tenant-Id": other})
    r = await ops.post(f"/ops/v1/tenants/{other}/block")
    assert r.status_code == 200, r.text

    url = "/open/v1/digital-employees/created"
    rows = (await c.http.get(url, headers=KEYS)).json()
    assert {(r["id"], r["tenant_id"] == other) for r in rows} == {
        (key["id"], False),
        (bare["id"], False),
        (elsewhere["id"], True),
    }
    first = (await c.http.get(url, params={"size": 2}, headers=KEYS)).json()
    rest = (
        await c.http.get(url, params={"size": 2, "after": first[-1]["id"]}, headers=KEYS)
    ).json()
    assert [r["id"] for r in first + rest] == [r["id"] for r in rows]

    r = await c.http.post(
        "/open/v1/digital-employees/granted",
        json={"ids": [key["id"], bare["id"], elsewhere["id"], agent["id"], zhang]},
        headers=KEYS,
    )
    held = r.json()
    assert set(held) == {key["id"], bare["id"], elsewhere["id"]}
    assert held[bare["id"]] == held[elsewhere["id"]] == {"data": [], "roles": []}
    assert [
        (d["app"], d["data_code"], d["data_id"], d["permission"]) for d in held[key["id"]]["data"]
    ] == [
        ("atlas", "AtlasKnowledgeBase", "kb-1", "READ"),
        ("mcp-gateway", "McpServer", "crm", "READ"),
    ]
    await ops.close()
    await boss.close()
    await c.close()


async def test_retiring_removes_the_digital_employee_and_everything_it_was_granted() -> None:
    c = await admin_client()
    zhang, _ = await make_user(c, "zhang.ming", await root_id(c))
    await _app(c)
    mcp_app = await _app(c, "MCP 网关", "mcp-gateway")
    await _data_type(mcp_app, "McpServer")
    key = await _stand_in(c, "key:1", zhang)
    await _share(c, KEYS, "McpServer", "crm", zhang, key["id"])
    url = f"/open/v1/digital-employees/{key['id']}"

    r = await c.http.delete(url, headers=H)
    assert r.status_code == 404 and r.json()["code"] == "DIGITAL_EMPLOYEE_NOT_FOUND"
    assert (
        await c.http.delete(f"/open/v1/digital-employees/{zhang}", headers=KEYS)
    ).status_code == 404

    assert (await c.http.delete(url, headers=KEYS)).json() == {"retired": True}
    assert (await c.http.get(f"/open/v1/users/{key['id']}", headers=KEYS)).status_code == 404
    acl = await c.http.get(
        "/open/v1/data-permissions/acl",
        params={"data_code": "McpServer", "data_id": "crm"},
        headers=KEYS,
    )
    assert [(a["permission"], a["subject"]["id"]) for a in acl.json()] == [("OWNER", zhang)]
    assert (await c.http.get("/open/v1/digital-employees/created", headers=KEYS)).json() == []
    await c.close()


async def test_retiring_waits_until_the_git_account_is_closed() -> None:
    c = await admin_client()
    zhang, _ = await make_user(c, "zhang.ming", await root_id(c))
    await _app(c, "MCP 网关", "mcp-gateway")
    key = await _stand_in(c, "key:1", zhang)
    url = f"/open/v1/digital-employees/{key['id']}"
    await _git(key["id"], "active")

    assert (await c.http.delete(url, headers=KEYS)).json() == {"retired": False}
    [row] = (await c.http.get("/open/v1/digital-employees/created", headers=KEYS)).json()
    assert row["status"] == "disabled"

    async with get_sessionmaker()() as session:
        with platform_scope(session):
            await session.execute(update(GitAccount).values(status="disabled"))
            await session.commit()
    assert (await c.http.delete(url, headers=KEYS)).json() == {"retired": True}
    await c.close()


async def test_the_last_owner_of_some_data_cannot_be_retired() -> None:
    c = await admin_client()
    zhang, _ = await make_user(c, "zhang.ming", await root_id(c))
    mcp_app = await _app(c, "MCP 网关", "mcp-gateway")
    await _data_type(mcp_app, "McpServer")
    key = await _stand_in(c, "key:1", zhang)
    await _share(c, KEYS, "McpServer", "crm", key["id"], zhang)
    url = f"/open/v1/digital-employees/{key['id']}"

    r = await c.http.delete(url, headers=KEYS)
    assert r.status_code == 409 and r.json()["code"] == "LAST_DATA_OWNER"
    assert (await c.http.get(f"/open/v1/users/{key['id']}", headers=KEYS)).status_code == 200
    await c.close()
