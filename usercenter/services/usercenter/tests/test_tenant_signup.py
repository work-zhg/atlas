"""自助注册企业在用户中心这一侧（c4-model/opscenter/design-tenant-signup.html）。

运营中心建租户时可以带上首个管理员自己设的密码：就用它、不要求改密、可以没有邮箱，也不能再补发临时
密码。给租户开通应用时，应用登记的「租户管理员角色」授给首个管理员（运营开通、自助注册一样）。
"""

from __future__ import annotations

from uuid import UUID, uuid4

from atlas_usercenter.db.models import Grant
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.db.tenancy import platform_scope
from sqlalchemy import func, select
from uc_testkit import STRONG, Client, OpsClient, make_tenant


async def _app_with_admin_role(ops: OpsClient, code: str) -> tuple[str, str]:
    """接入一个应用、建一个内置角色，登记成它的租户管理员角色 → (应用 id, 角色 id)。"""
    r = await ops.post("/ops/v1/apps", {"name": f"{code} 应用", "code": code})
    assert r.status_code == 201, r.text
    app_id = r.json()["app"]["id"]
    # 内置角色的编码全平台唯一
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


def _signup(code: str, password: str, **extra: object) -> dict[str, object]:
    return {
        "uuid": str(uuid4()),
        "code": code,
        "name": "星河科技",
        "max_users": 5,
        "apps": ["atlas"],
        "apps_for_everyone": True,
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
    # 企业代码被占用了（大小写不论）；只回答是或否
    assert (await ops.get("/ops/v1/tenant-codes/xinghe")).json() == {"taken": True}
    assert (await ops.get("/ops/v1/tenant-codes/XingHe")).json() == {"taken": True}

    # 用自己设的密码直接登录，不要求改密；没有邮箱
    c = Client()
    r = await c.login("zhangsan", STRONG, tenant="xinghe")
    assert r.status_code == 200 and r.json()["must_change_password"] is False, r.text
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["user"]["email"] is None and me["first_login"] is False
    assert me["user"]["status"] == "active"
    # 开通的应用全员可用；拿到了应用的租户管理员角色
    assert [a["code"] for a in (await c.get("/api/v1/me/apps")).json()] == ["atlas"]
    assert await _grants(role, admin_id) == 1

    # 重做（同一个 uuid、带密码）：不重发临时密码，他的密码照样能用
    again = await ops.post("/ops/v1/tenants", body)
    assert again.status_code == 200 and again.json()["temp_password"] is None, again.text
    assert (await Client().login("zhangsan", STRONG, tenant="xinghe")).status_code == 200
    assert await _grants(role, admin_id) == 1
    # 密码是他自己设的：不能补发临时密码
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
    # 运营开通（没带密码）照旧要邮箱
    body = _signup("xinghe", STRONG)
    body["admin"] = {"account": "zhangsan", "name": "张三"}
    r = await ops.post("/ops/v1/tenants", body)
    assert r.status_code == 422 and r.json()["details"]["field"] == "email", r.text
    await ops.close()


async def test_enabling_an_app_later_grants_its_tenant_admin_role() -> None:
    ops = OpsClient()
    tid, boss = await make_tenant(ops, "acme")
    boss_id = (await boss.get("/api/v1/auth/me")).json()["user"]["id"]
    app_id, role = await _app_with_admin_role(ops, "teamflow")
    for _ in range(2):  # 再开一次也不重复授
        r = await ops.put(f"/ops/v1/tenants/{tid}/apps/{app_id}", {"enabled": True})
        assert r.status_code == 200, r.text
    assert await _grants(role, boss_id) == 1
    # 租户管理员角色只能是这个应用自己的内置角色
    other, _ = await _app_with_admin_role(ops, "other")
    r = await ops.patch(f"/ops/v1/apps/{other}", {"tenant_admin_role_id": role})
    assert r.status_code == 422 and r.json()["code"] == "ROLE_NOT_FOUND"
    # 角色删了，登记跟着清掉
    assert (await ops.delete(f"/ops/v1/roles/{role}")).status_code == 200
    assert (await ops.get(f"/ops/v1/apps/{app_id}")).json()["tenant_admin_role_id"] is None
    for x in (ops, boss):
        await x.close()


async def test_password_rules_without_login() -> None:
    c = Client()
    r = await c.get("/api/v1/auth/password-policy")
    assert r.status_code == 200
    assert r.json()["password_rules"]["min_len"] >= 8 and r.json()["password_policy"]
    await c.close()
