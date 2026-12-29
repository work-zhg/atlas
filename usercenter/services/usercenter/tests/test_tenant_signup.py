from __future__ import annotations

from uuid import UUID, uuid4

from atlas_usercenter.db.models import AuditEvent, Grant, TenantApp
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.kernel.tenancy import platform_scope
from sqlalchemy import func, select
from uc_testkit import STRONG, Client, OpsClient, make_app, make_tenant


async def _app_with_admin_role(ops: OpsClient, code: str) -> tuple[str, str]:
    r = await ops.post("/ops/v1/apps", {"name": f"{code} 应用", "code": code})
    assert r.status_code == 201, r.text
    app_id = r.json()["app"]["id"]
    r = await ops.post(
        f"/ops/v1/apps/{app_id}/roles", {"name": "管理员", "code": f"{code.upper()}_ADMIN"}
    )
    assert r.status_code == 201, r.text
    role = r.json()["id"]
    r = await ops.patch(f"/ops/v1/apps/{app_id}", {"tenant_admin_role_id": role})
    assert r.status_code == 200 and r.json()["tenant_admin_role_id"] == role, r.text
    return app_id, role


async def _grants(role: str, user: str) -> int:
    async with get_sessionmaker()() as s:
        with platform_scope(s):
            n = await s.scalar(
                select(func.count())
                .select_from(Grant)
                .where(Grant.role_uuid == UUID(role), Grant.user_uuid == UUID(user))
            )
    return int(n or 0)


async def _role_audits(role: str) -> list[tuple[UUID | None, str]]:
    async with get_sessionmaker()() as s:
        rows = await s.execute(
            select(AuditEvent.tenant_uuid, AuditEvent.action).where(
                AuditEvent.target_uuid == UUID(role), AuditEvent.action == "grant.add_role"
            )
        )
        return [(t, a) for t, a in rows]


def _signup(code: str, password: str, **extra: object) -> dict[str, object]:
    return {
        "uuid": str(uuid4()),
        "code": code,
        "name": "星河科技",
        "max_users": 5,
        "admin": {"account": "zhangsan", "name": "张三", "password": password},
        **extra,
    }


async def test_tenant_with_the_admins_own_password() -> None:
    ops = OpsClient()
    _app, role = await _app_with_admin_role(ops, "atlas")
    assert (await ops.get("/ops/v1/tenant-codes/xinghe")).json() == {"taken": False}

    body = _signup("xinghe", STRONG)
    r = await ops.post("/ops/v1/tenants", body)
    assert r.status_code == 201, r.text
    assert r.json()["temp_password"] is None
    admin_id = r.json()["admin"]["id"]
    tid = r.json()["tenant"]["id"]
    assert (await ops.get("/ops/v1/tenant-codes/xinghe")).json() == {"taken": True}
    assert (await ops.get("/ops/v1/tenant-codes/XingHe")).json() == {"taken": True}

    c = Client()
    r = await c.login("zhangsan", STRONG, tenant="xinghe")
    assert r.status_code == 200 and r.json()["must_change_password"] is False, r.text
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["user"]["email"] is None and me["first_login"] is False
    assert me["user"]["status"] == "active"
    assert [a["code"] for a in (await c.get("/api/v1/me/apps")).json()] == ["atlas"]
    assert await _grants(role, admin_id) == 1

    again = await ops.post("/ops/v1/tenants", body)
    assert again.status_code == 200 and again.json()["temp_password"] is None, again.text
    assert (await Client().login("zhangsan", STRONG, tenant="xinghe")).status_code == 200
    assert await _grants(role, admin_id) == 1
    r = await ops.post(f"/ops/v1/tenants/{tid}/admin-password")
    assert r.status_code == 409 and r.json()["code"] == "ADMIN_ACTIVATED"
    for x in (ops, c):
        await x.close()


async def test_weak_password_is_refused_and_nothing_is_left() -> None:
    ops = OpsClient()
    await _app_with_admin_role(ops, "atlas")
    r = await ops.post("/ops/v1/tenants", _signup("xinghe", "short"))
    assert r.status_code == 422 and r.json()["code"] == "PASSWORD_POLICY", r.text
    assert (await ops.get("/ops/v1/tenant-codes/xinghe")).json() == {"taken": False}
    body = _signup("xinghe", STRONG)
    body["admin"] = {"account": "zhangsan", "name": "张三"}
    r = await ops.post("/ops/v1/tenants", body)
    assert r.status_code == 422 and r.json()["details"]["field"] == "email", r.text
    await ops.close()


async def test_a_new_app_is_usable_at_once_and_first_admins_get_its_admin_role() -> None:
    ops = OpsClient()
    tid, boss = await make_tenant(ops, "acme")
    boss_id = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]
    app_id, role = await _app_with_admin_role(ops, "teamflow")
    assert [a["code"] for a in (await boss.get("/api/v1/me/apps")).json()] == ["teamflow"]
    assert await _grants(role, boss_id) == 1
    given = await _role_audits(role)
    assert {t for t, _ in given} >= {UUID(tid)} and all(t for t, _ in given)
    for _ in range(2):
        r = await ops.patch(f"/ops/v1/apps/{app_id}", {"tenant_admin_role_id": role})
        assert r.status_code == 200, r.text
        r = await ops.put(f"/ops/v1/tenants/{tid}/apps/{app_id}", {"enabled": True})
        assert r.status_code == 200, r.text
    assert await _grants(role, boss_id) == 1
    other, _ = await _app_with_admin_role(ops, "other")
    r = await ops.patch(f"/ops/v1/apps/{other}", {"tenant_admin_role_id": role})
    assert r.status_code == 422 and r.json()["code"] == "ROLE_NOT_FOUND"
    assert (await ops.delete(f"/ops/v1/roles/{role}")).status_code == 200
    assert (await ops.get(f"/ops/v1/apps/{app_id}")).json()["tenant_admin_role_id"] is None
    for x in (ops, boss):
        await x.close()


async def test_only_a_blocked_company_cannot_use_an_app() -> None:
    ops = OpsClient()
    app_id, role = await _app_with_admin_role(ops, "teamflow")
    message = (await make_app("消息服务", "message"))["app"]["id"]
    acme_id, acme = await make_tenant(ops, "acme", blocked=("teamflow",))
    other_id, other = await make_tenant(ops, "other")

    async def usable(c: Client) -> list[str]:
        return [a["code"] for a in (await c.get("/api/v1/me/apps")).json()]

    async def switches(tid: str) -> dict[str, bool]:
        rows = (await ops.get(f"/ops/v1/tenants/{tid}/apps")).json()
        return {a["app"]["code"]: a["enabled"] for a in rows}

    async def rows_of(tid: str) -> int:
        async with get_sessionmaker()() as s:
            with platform_scope(s):
                n = await s.scalar(
                    select(func.count())
                    .select_from(TenantApp)
                    .where(TenantApp.tenant_uuid == UUID(tid))
                )
        return int(n or 0)

    assert await usable(acme) == ["message"] and await usable(other) == ["teamflow", "message"]
    assert await switches(acme_id) == {"teamflow": False, "message": True}
    assert (await rows_of(acme_id), await rows_of(other_id)) == (1, 0)
    using = {a["code"]: a["tenants"] for a in (await ops.get("/ops/v1/apps")).json()}
    assert (using["teamflow"], using["message"]) == (2, 3)
    boss_id = (await acme.get("/api/v1/auth/me")).json()["user"]["id"]
    assert await _grants(role, boss_id) == 0

    r = await ops.put(f"/ops/v1/tenants/{acme_id}/apps/{app_id}", {"enabled": True})
    assert r.status_code == 200, r.text
    assert await usable(acme) == ["teamflow", "message"]
    assert await _grants(role, boss_id) == 1
    r = await ops.put(f"/ops/v1/tenants/{other_id}/apps/{message}", {"enabled": False})
    assert r.status_code == 200, r.text
    assert await usable(other) == ["teamflow"] and await usable(acme) == ["teamflow", "message"]
    for x in (ops, acme, other):
        await x.close()


async def test_apps_the_platform_switched_off_are_not_shown_to_companies() -> None:
    ops = OpsClient()
    app_id, role = await _app_with_admin_role(ops, "trial")
    _tid, boss = await make_tenant(ops, "acme")
    me = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]

    async def shown() -> list[bool]:
        apps = (await boss.get("/api/v1/apps")).json()
        roles = (await boss.get("/api/v1/roles")).json()
        mine = (await boss.get(f"/api/v1/users/{me}/apps")).json()
        return [
            app_id in {a["id"] for a in apps},
            role in {r["id"] for group in roles for r in group["roles"]},
            app_id in {a["id"] for a in mine},
            (await boss.get(f"/api/v1/apps/{app_id}")).status_code == 200,
        ]

    assert await shown() == [True] * 4
    assert (await ops.post(f"/ops/v1/apps/{app_id}/disable")).status_code == 200
    assert await shown() == [False] * 4
    assert (await ops.post(f"/ops/v1/apps/{app_id}/enable")).status_code == 200
    assert await shown() == [True] * 4
    for x in (ops, boss):
        await x.close()


async def test_blocking_an_unknown_app_is_refused() -> None:
    ops = OpsClient()
    body = {**_signup("xinghe", STRONG), "blocked_apps": ["nope"]}
    r = await ops.post("/ops/v1/tenants", body)
    assert (r.status_code, r.json()["code"]) == (422, "APP_NOT_FOUND"), r.text
    assert r.json()["details"]["field"] == "blocked_apps"
    assert (await ops.get("/ops/v1/tenant-codes/xinghe")).json() == {"taken": False}
    await ops.close()


async def test_password_rules_without_login() -> None:
    c = Client()
    r = await c.get("/api/v1/auth/password-policy")
    assert r.status_code == 200
    assert r.json()["password_rules"]["min_len"] >= 8 and r.json()["password_policy"]
    await c.close()
