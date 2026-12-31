from __future__ import annotations

from atlas_usercenter.db.models import TenantApp
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.errors import AppError, Conflict
from atlas_usercenter.kernel.audit import Actor
from atlas_usercenter.kernel.tenancy import tenant_scope
from atlas_usercenter.provisioning.service import TenantProvisioning
from atlas_usercenter.provisioning.spec import AdminSpec
from atlas_usercenter.settings import get_settings
from uc_testkit import Client, OpsClient, make_tenant

OPSCENTER = {
    "name": "运营中心",
    "description": "管平台本身",
    "home_url": "/opscenter-ui/",
    "system_only": True,
    "operations": [{"module": "运营", "code": "ops:audit", "name": "查看运营审计"}],
    "data_types": [
        {"code": "OpsTenant", "name": "租户运营"},
        {"code": "OpsMcp", "name": "MCP 网关运营"},
    ],
    "roles": [{"code": "OPS_AUDITOR", "name": "运营审计员", "operations": ["ops:audit"]}],
}


async def _open_system(code: str, company: str, admin: AdminSpec) -> str:
    async with get_sessionmaker()() as s:
        opened = await TenantProvisioning(s, Actor.system(), get_settings()).open_system(
            code, company, admin
        )
        await s.commit()
    assert opened.temp_password
    return opened.temp_password


async def _system_tenant() -> tuple[str, Client]:
    temp = await _open_system(
        "platform", "平台运营", AdminSpec(account="ops", name="运营负责人", email="o@p.com")
    )
    boss = Client()
    await boss.login_and_activate("ops", temp, tenant="platform")
    return temp, boss


async def test_only_one_system_tenant() -> None:
    await _system_tenant()
    try:
        await _open_system("platform2", "x", AdminSpec(account="a", name="a", email="a@a.com"))
        raise AssertionError("应该拒绝")
    except Conflict as exc:
        assert exc.code == "SYSTEM_TENANT_EXISTS"


async def test_system_tenant_cannot_be_blocked_deleted_or_expire() -> None:
    _, boss = await _system_tenant()
    ops = OpsClient()
    sys_id = await ops.tenant_id("platform")
    rows = {t["code"]: t for t in (await ops.get("/ops/v1/tenants")).json()}
    assert rows["platform"]["is_system"] is True and rows["default"]["is_system"] is False
    for r in (
        await ops.post(f"/ops/v1/tenants/{sys_id}/block"),
        await ops.delete(f"/ops/v1/tenants/{sys_id}"),
        await ops.patch(f"/ops/v1/tenants/{sys_id}", {"expires_at": "2030-01-01T00:00:00Z"}),
    ):
        assert (r.status_code, r.json()["code"]) == (409, "SYSTEM_TENANT"), r.text
    assert (await ops.patch(f"/ops/v1/tenants/{sys_id}", {"name": "平台运营部"})).status_code == 200
    await ops.close()
    await boss.close()


async def test_catalog_sync_is_idempotent() -> None:
    ops = OpsClient()
    r = await ops.put("/ops/v1/catalog/apps/opscenter", OPSCENTER)
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["system_only"] is True and first["code"] == "opscenter"
    again = (await ops.put("/ops/v1/catalog/apps/opscenter", OPSCENTER)).json()
    assert again["id"] == first["id"] and again["version"] == first["version"]
    more = {
        **OPSCENTER,
        "data_types": [*OPSCENTER["data_types"], {"code": "OpsModel", "name": "模型平台运营"}],
        "roles": [{"code": "OPS_AUDITOR", "name": "审计员", "operations": ["ops:audit"]}],
    }
    assert (await ops.put("/ops/v1/catalog/apps/opscenter", more)).status_code == 200
    dts = (await ops.get(f"/ops/v1/apps/{first['id']}/data-types")).json()
    assert sorted(d["code"] for d in dts) == ["OpsMcp", "OpsModel", "OpsTenant"]
    roles = (await ops.get(f"/ops/v1/apps/{first['id']}/roles")).json()
    assert [r["name"] for r in roles if r["code"] == "OPS_AUDITOR"] == ["审计员"]
    await ops.close()


async def test_system_only_app_only_for_system_tenant() -> None:
    _, sys_boss = await _system_tenant()
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/opscenter", OPSCENTER)).json()
    acme_id, acme_boss = await make_tenant(ops, "acme")
    r = await ops.put(f"/ops/v1/tenants/{acme_id}/apps/{app['id']}", {"enabled": True})
    assert (r.status_code, r.json()["code"]) == (409, "SYSTEM_ONLY_APP")
    listed = {t["code"]: t["tenants"] for t in (await ops.get("/ops/v1/apps")).json()}
    assert listed["opscenter"] == 1
    called = (
        await sys_boss.http.get("/open/v1/tenants", headers={"X-Caller-App": "opscenter"})
    ).json()
    assert [t["code"] for t in called] == ["platform"]
    assert "opscenter" not in {
        a["app"]["code"] for a in (await ops.get(f"/ops/v1/tenants/{acme_id}/apps")).json()
    }

    async def snapshot(boss: Client) -> dict:
        me = (await boss.get("/api/v1/auth/me")).json()
        r = await boss.http.get(
            f"/open/v1/users/{me['user']['id']}/authz",
            headers={"X-Caller-App": "opscenter", "X-Tenant-Id": me["tenant"]["id"]},
        )
        return {"status": r.status_code, **r.json()}

    assert (await snapshot(sys_boss))["can_access"] is True
    async with get_sessionmaker()() as s:
        from uuid import UUID

        with tenant_scope(s, UUID(acme_id)):
            s.add(TenantApp(app_uuid=UUID(app["id"])))
            await s.commit()
    snap = await snapshot(acme_boss)
    assert snap["status"] == 403 or snap.get("can_access") is False, snap
    for x in (ops, sys_boss, acme_boss):
        await x.close()


async def _move_system(code: str) -> tuple[str, str | None, list[str]]:
    async with get_sessionmaker()() as s:
        moved = await TenantProvisioning(s, Actor.system(), get_settings()).move_system(code)
        got = (
            moved.tenant.code,
            moved.previous.code if moved.previous else None,
            [a.code for a in moved.apps],
        )
        await s.commit()
    return got


async def _opened_apps(ops: OpsClient, tenant_id: str) -> set[str]:
    rows = (await ops.get(f"/ops/v1/tenants/{tenant_id}/apps")).json()
    return {a["app"]["code"] for a in rows if a["enabled"]}


async def test_move_system_tenant_to_existing_company() -> None:
    _, sys_boss = await _system_tenant()
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/opscenter", OPSCENTER)).json()
    old_id = await ops.tenant_id("platform")
    assert "opscenter" in await _opened_apps(ops, old_id)
    r = await ops.put(f"/ops/v1/tenants/{old_id}/apps/{app['id']}", {"enabled": False})
    assert r.status_code == 200, r.text
    assert "opscenter" not in await _opened_apps(ops, old_id)
    acme_id, acme_boss = await make_tenant(ops, "acme")

    assert await _move_system("acme") == ("acme", "platform", ["opscenter"])
    rows = {t["code"]: t["is_system"] for t in (await ops.get("/ops/v1/tenants")).json()}
    assert (rows["acme"], rows["platform"]) == (True, False)
    assert "opscenter" in await _opened_apps(ops, acme_id)
    assert "opscenter" not in await _opened_apps(ops, old_id)
    r = await ops.post(f"/ops/v1/tenants/{acme_id}/block")
    assert (r.status_code, r.json()["code"]) == (409, "SYSTEM_TENANT")
    assert (await ops.post(f"/ops/v1/tenants/{old_id}/block")).status_code == 200
    assert (await ops.delete(f"/ops/v1/tenants/{old_id}")).status_code == 200
    assert await _move_system("acme") == ("acme", None, [])
    for x in (ops, sys_boss, acme_boss):
        await x.close()


async def test_move_system_tenant_refuses_unusable_company() -> None:
    _, sys_boss = await _system_tenant()
    ops = OpsClient()
    acme_id, acme_boss = await make_tenant(ops, "acme")
    r = await ops.patch(f"/ops/v1/tenants/{acme_id}", {"expires_at": "2099-01-01T00:00:00Z"})
    assert r.status_code == 200, r.text
    for code, want in (("acme", "SYSTEM_TENANT_UNUSABLE"), ("nobody", "TENANT_NOT_FOUND")):
        try:
            await _move_system(code)
            raise AssertionError("应该拒绝")
        except AppError as exc:
            assert exc.code == want
    rows = {t["code"]: t["is_system"] for t in (await ops.get("/ops/v1/tenants")).json()}
    assert (rows["acme"], rows["platform"]) == (False, True)
    for x in (ops, sys_boss, acme_boss):
        await x.close()


ALERTS = {
    "name": "监控告警",
    "operations": [
        {"module": "告警", "code": "alert:manage", "name": "管理告警"},
        {"module": "告警", "code": "alert:platform", "name": "管理平台告警"},
    ],
    "roles": [
        {"code": "ALERT_ADMIN", "name": "告警配置", "operations": ["alert:manage"]},
        {
            "code": "PLATFORM_ALERT_ADMIN",
            "name": "平台告警配置",
            "operations": ["alert:manage", "alert:platform"],
            "system_only": True,
        },
    ],
}


async def _role_ids(boss: Client) -> dict[str, str]:
    groups = (await boss.get("/api/v1/roles")).json()
    return {r["code"]: r["id"] for g in groups for r in g["roles"]}


async def _grant(boss: Client, role_id: str) -> tuple[int, str | None]:
    me = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]
    r = await boss.post(
        "/api/v1/grants",
        {"kind": "role", "target_ids": [role_id], "subjects": [{"type": "user", "id": me}]},
    )
    return r.status_code, r.json().get("code")


async def _codes(boss: Client, app: str) -> tuple[list[str], list[str]]:
    me = (await boss.get("/api/v1/auth/me")).json()
    r = await boss.http.get(
        f"/open/v1/users/{me['user']['id']}/authz",
        headers={"X-Caller-App": app, "X-Tenant-Id": me["tenant"]["id"]},
    )
    return r.json()["roles"], r.json()["permissions"]


async def test_platform_role_is_hidden_from_other_companies() -> None:
    _, sys_boss = await _system_tenant()
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/monitoring", ALERTS)).json()
    _, acme = await make_tenant(ops, "acme")

    assert {"ALERT_ADMIN", "PLATFORM_ALERT_ADMIN"} <= (await _role_ids(sys_boss)).keys()
    seen = await _role_ids(acme)
    assert "ALERT_ADMIN" in seen and "PLATFORM_ALERT_ADMIN" not in seen
    platform = (await _role_ids(sys_boss))["PLATFORM_ALERT_ADMIN"]
    assert (await acme.get(f"/api/v1/roles/{platform}")).status_code == 404
    assert await _grant(acme, platform) == (422, "TARGET_NOT_FOUND")
    r = await acme.post(
        "/api/v1/positions", {"code": "OPS", "name": "运维", "role_ids": [platform]}
    )
    assert (r.status_code, r.json()["code"]) == (422, "TARGET_NOT_FOUND")
    assert (await _grant(sys_boss, platform))[0] == 201
    assert await _codes(sys_boss, "monitoring") == (
        ["PLATFORM_ALERT_ADMIN"],
        ["alert:manage", "alert:platform"],
    )

    listed = (await acme.get(f"/api/v1/apps/{app['id']}/operations")).json()
    assert [o["code"] for o in listed] == ["alert:manage"]
    every = {
        o["code"]: o["id"]
        for o in (await sys_boss.get(f"/api/v1/apps/{app['id']}/operations")).json()
    }
    own = {"name": "自建", "code": "OWN"}
    mine = (await acme.post(f"/api/v1/apps/{app['id']}/roles", own)).json()["id"]
    r = await acme.put(f"/api/v1/roles/{mine}/operations", {"ids": [every["alert:platform"]]})
    assert (r.status_code, r.json()["code"]) == (403, "SYSTEM_ONLY_OPERATION")
    r = await acme.post(
        f"/api/v1/apps/{app['id']}/roles", {"name": "照抄", "code": "COPY", "copy_from": platform}
    )
    assert r.status_code == 404
    for x in (ops, sys_boss, acme):
        await x.close()


async def test_platform_role_stops_working_when_platform_company_changes() -> None:
    _, old_boss = await _system_tenant()
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/monitoring", ALERTS)).json()
    platform = (await _role_ids(old_boss))["PLATFORM_ALERT_ADMIN"]
    r = await old_boss.post(
        f"/api/v1/apps/{app['id']}/roles",
        {"name": "照抄平台的", "code": "COPIED", "copy_from": platform},
    )
    assert r.status_code == 201 and r.json()["system_only"] is True, r.text
    for role in (platform, r.json()["id"]):
        assert (await _grant(old_boss, role))[0] == 201
    _, acme = await make_tenant(ops, "acme")
    assert "alert:platform" in (await _codes(old_boss, "monitoring"))[1]

    await _move_system("acme")
    assert await _codes(old_boss, "monitoring") == ([], [])
    grants = (await old_boss.get("/api/v1/grants")).json()["items"]
    assert {g["target"]["code"] for g in grants} == {"UC_SUPER"}
    assert "PLATFORM_ALERT_ADMIN" in await _role_ids(acme)
    for x in (ops, old_boss, acme):
        await x.close()


async def test_admin_role_for_every_company_cannot_be_platform_only() -> None:
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/monitoring", ALERTS)).json()
    roles = {r["code"]: r["id"] for r in (await ops.get(f"/ops/v1/apps/{app['id']}/roles")).json()}
    path = f"/ops/v1/apps/{app['id']}"
    r = await ops.patch(path, {"tenant_admin_role_id": roles["PLATFORM_ALERT_ADMIN"]})
    assert (r.status_code, r.json()["code"]) == (422, "ROLE_NOT_FOUND")
    r = await ops.patch(path, {"tenant_admin_role_id": roles["ALERT_ADMIN"]})
    assert r.status_code == 200, r.text
    r = await ops.patch(f"/ops/v1/roles/{roles['ALERT_ADMIN']}", {"system_only": True})
    assert (r.status_code, r.json()["code"]) == (409, "ADMIN_ROLE_FOR_ALL")
    await ops.close()
