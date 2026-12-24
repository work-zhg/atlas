"""运营中心（c4-model/opscenter/）：运营人员与模块权限、租户的开通 / 停用 / 恢复 / 关闭 / 补建、
系统代理。


权限     运营人员是用户中心里系统租户的人（经网关的身份头进来）；按模块授「全部」级别：只读看、
        读写改、Owner 做不可恢复的；查审计要 ops:audit；普通租户的人进不来；系统租户不能停用、关闭
开通     第一步在接口里同步跑，临时密码只在响应里；之后按登记顺序调各系统的创建（带上开通时给它
        填的参数，如份额）；失败退避重试，可以立即重做
停用     只挡住用户中心的入口，不通知业务系统（它们不知道租户状态）；恢复只放开入口
关闭     只能关已停用的、企业代码要输对；各系统分批删到没有剩，最后删用户中心里的租户
补建     新登记的系统：对现有每个租户调一次它的创建
到期     不另外发起停用：用户中心把到期算作挡住
代理     只放行白名单（应用目录、份额…）；建租户、创建、删除、挡住只能经租户操作
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import mock_pg
import pytest
from atlas_opscenter.db.models import AuditEntry, OperationStep, TenantOperation
from atlas_opscenter.db.session import get_sessionmaker
from atlas_opscenter.gateway import sent_as_is, stamp_of
from atlas_opscenter.tenants import OperationSweeper, backoff
from conftest import ALL_MODULES, Console, World, admin_console, operator, system_tenant, uc_user
from sqlalchemy import select, update


def test_backoff_stays_at_the_cap_however_often_it_failed() -> None:
    """卡住的操作会一直重试：失败几万次也按上限等，不能算溢出（那样等于每轮立刻重试）。"""
    assert [backoff(n, rejected=False).total_seconds() for n in (1, 2, 3)] == [10, 20, 40]
    for n in (7, 44, 50_000):
        assert backoff(n, rejected=False) == timedelta(minutes=10)
        assert backoff(n, rejected=True) == timedelta(hours=1)


async def _open(c: Console, code: str = "xinghe", **extra: Any) -> dict[str, Any]:
    body = {
        "code": code,
        "name": "星河科技",
        "admin": {"account": "wangwu", "name": "王五", "email": f"wangwu@{code}.example"},
        "max_users": 50,
        **extra,
    }
    r = await c.post("/api/tenants", body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def _uc_tenant(c: Console, tenant_id: str) -> dict[str, Any]:
    r = await c.get(f"/api/tenants/{tenant_id}")
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def _settle(world: World, rounds: int = 10) -> None:
    for _ in range(rounds):
        await world.sweeper.tick()


async def _due_now() -> None:
    """把退避等待拨到现在（测试不真等）。"""
    async with get_sessionmaker()() as s:
        await s.execute(
            update(OperationStep)
            .where(OperationStep.status == "FAILED")
            .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()


# ───────────────────────────── 运营人员与模块权限


async def test_without_gateway_identity_is_401_and_other_tenants_are_403(world: World) -> None:
    assert (await Console(world.ops).get("/api/me")).json()["code"] == "NOT_LOGGED_IN"
    await world.ops.state.catalog_sync.run()
    # 普通租户（default）的人：用户中心的快照是不可访问（运营中心只能开给系统租户）
    from atlas_usercenter.db.models import Tenant
    from atlas_usercenter.db.session import get_sessionmaker as uc_sessions
    from atlas_usercenter.kernel.tenancy import platform_scope

    async with uc_sessions()() as s:
        with platform_scope(s):
            dflt = await s.scalar(select(Tenant).where(Tenant.code == "default"))
    outsider = Console(world.ops, await uc_user(dflt.uuid, "zhang.san"), dflt.uuid)
    r = await outsider.get("/api/me")
    assert (r.status_code, r.json()["code"]) == (403, "NOT_OPERATOR")


async def test_module_levels_decide_what_one_can_do(world: World) -> None:
    c = await operator(world.ops, {"OpsAlpha": "WRITE", "OpsBeta": "READ"}, account="xiao.zhou")
    me = (await c.get("/api/me")).json()
    levels = {m["code"]: m["level"] for m in me["modules"]}
    assert levels == {
        "OpsTenant": "NONE",
        "OpsUserCenter": "NONE",
        "OpsAlpha": "WRITE",
        "OpsBeta": "READ",
    }
    assert me["can_audit"] is False
    # 甲：能看能改；乙：只能看；租户模块没授 → 连列表都看不到；审计要 ops:audit
    assert (await c.get("/api/systems/alpha/proxy/capacity")).status_code == 200
    some = "00000000-0000-0000-0000-0000000000a1"
    r = await c.send("PUT", f"/api/systems/alpha/proxy/quotas/{some}", {"storage_bytes": 1})
    assert r.status_code == 200, r.text
    r = await c.send("PUT", f"/api/systems/beta/proxy/quotas/{some}", {"storage_bytes": 1})
    assert r.json()["code"] in ("MODULE_FORBIDDEN", "NOT_ALLOWED")
    r = await c.get("/api/tenants")
    assert (r.status_code, r.json()["code"]) == (403, "MODULE_FORBIDDEN")
    assert (await c.get("/api/audit")).json()["code"] == "PERMISSION_DENIED"
    r = await c.get("/api/systems/usercenter/proxy/apps")
    assert r.json()["code"] == "MODULE_FORBIDDEN"
    # 审计记在模块下
    async with get_sessionmaker()() as s:
        rows = list(await s.scalars(select(AuditEntry).where(AuditEntry.action == "system.put")))
    assert [(r.module, r.operator_name) for r in rows] == [("OpsAlpha", "xiao.zhou")]


async def test_irreversible_operations_need_owner(world: World) -> None:
    boss = await admin_console(world.ops)
    tenant = (await _open(boss))["tenant"]["id"]
    await _settle(world)
    c = await operator(world.ops, {"OpsTenant": "WRITE", "OpsUserCenter": "WRITE"}, account="li.si")
    assert (await c.post(f"/api/tenants/{tenant}/suspend", {})).status_code == 202
    await _settle(world)
    r = await c.post(f"/api/tenants/{tenant}/close", {"confirm_code": "xinghe"})
    assert (r.status_code, r.json()["code"]) == (403, "MODULE_FORBIDDEN")
    r = await c.post(f"/api/tenants/{tenant}/admin-password")
    assert r.json()["code"] == "MODULE_FORBIDDEN"
    # 用户中心模块：建应用读写就够，轮换凭据要 Owner
    app = (
        await c.post("/api/systems/usercenter/proxy/apps", {"name": "客户管理", "code": "crm"})
    ).json()
    r = await c.post(f"/api/systems/usercenter/proxy/apps/{app['app']['id']}/rotate-secret")
    assert r.json()["code"] == "MODULE_FORBIDDEN"
    r = await boss.post(f"/api/systems/usercenter/proxy/apps/{app['app']['id']}/rotate-secret")
    assert r.status_code == 200, r.text
    # 给租户开通应用归租户模块（不归用户中心模块）
    only_uc = await operator(world.ops, {"OpsUserCenter": "OWNER"}, account="wang.wu")
    r = await only_uc.send(
        "PUT",
        f"/api/systems/usercenter/proxy/tenants/{tenant}/apps/{app['app']['id']}",
        {"enabled": True},
    )
    assert r.json()["code"] == "MODULE_FORBIDDEN"


async def test_system_tenant_cannot_be_suspended_or_closed(world: World) -> None:
    boss = await admin_console(world.ops)
    sys_tenant, _ = await system_tenant()
    r = await boss.post(f"/api/tenants/{sys_tenant}/suspend", {})
    assert (r.status_code, r.json()["code"]) == (409, "SYSTEM_TENANT")
    r = await boss.post(f"/api/tenants/{sys_tenant}/close", {"confirm_code": "platform"})
    assert (r.status_code, r.json()["code"]) == (409, "SYSTEM_TENANT")
    rows = {t["code"]: t for t in (await boss.get("/api/tenants")).json()["data"]}
    assert rows["platform"]["is_system"] is True


async def test_catalog_sync_registers_every_module_and_opens_once(world: World) -> None:
    sync = world.ops.state.catalog_sync
    await sync.run()
    await sync.run()  # 幂等
    boss = await admin_console(world.ops)
    apps = (await boss.get("/api/systems/usercenter/proxy/apps")).json()
    app = next(a for a in apps if a["code"] == "opscenter")
    assert app["system_only"] is True
    types = (await boss.get(f"/api/systems/usercenter/proxy/apps/{app['id']}/data-types")).json()
    assert sorted(d["code"] for d in types) == sorted(ALL_MODULES)


async def test_open_hands_over_the_temp_password_once_then_creates_in_each_system(
    world: World,
) -> None:
    c = await admin_console(world.ops)
    quota = {"running_runs": 20, "sandboxes": 30, "storage_bytes": 1024}
    out = await _open(c, quotas={"alpha": quota}, params={"beta": {"flag": True}})
    assert out["temp_password"] and out["admin"]["account"] == "wangwu"
    tid = out["tenant"]["id"]
    assert [(s["system"], s["action"], s["status"]) for s in out["operation"]["steps"]] == [
        ("usercenter", "CREATE_TENANT", "DONE"),
        ("alpha", "CREATE", "PENDING"),
        ("beta", "CREATE", "PENDING"),
    ]

    await _settle(world)
    # 各系统的创建带上开通时给它填的参数：份额并进 alpha 的参数里
    assert world.alpha.created[tid]["params"] == quota
    assert world.beta.created[tid]["params"] == {"flag": True}
    # 带上了企业基本信息（首个管理员）和初始化开关（这两个假系统没有初始化项）
    assert world.alpha.created[tid]["basics"]["admin_account"] == "wangwu"
    assert world.alpha.created[tid]["basics"]["admin_uuid"] == out["admin"]["id"]
    assert world.alpha.created[tid]["setup"] == {}
    detail = await _uc_tenant(c, tid)
    assert detail["tenant"]["code"] == "xinghe" and detail["tenant"]["status"] == "active"
    assert detail["operations"][0]["status"] == "DONE"
    # 临时密码不进审计；「发起」的审计在操作结束后补记了结果
    async with get_sessionmaker()() as s:
        rows = list(await s.scalars(select(AuditEntry).where(AuditEntry.action == "tenant.open")))
    assert len(rows) == 1 and rows[0].result == "OK"
    assert out["temp_password"] not in str(rows[0].detail)

    # 首个管理员没登录过：可以补发（旧的作废）；之后的列表里能看到它
    r = await c.post(f"/api/tenants/{tid}/admin-password")
    assert r.status_code == 200 and r.json()["temp_password"] != out["temp_password"]
    listed = {t["code"]: t for t in (await c.get("/api/tenants")).json()["data"]}
    assert listed["xinghe"]["operation"] is None
    await c.close()


async def test_tenant_list_is_paged_searched_and_filtered(world: World) -> None:
    c = await admin_console(world.ops)
    soon = (datetime.now(UTC) + timedelta(days=5)).isoformat()
    ids = {
        "aa": (await _open(c, "aa"))["tenant"]["id"],
        "bb": (await _open(c, "bb", expires_at=soon))["tenant"]["id"],
        "cc": (await _open(c, "cc"))["tenant"]["id"],
    }
    assert len((await c.get("/api/tenants/in-progress")).json()) == 3
    await _settle(world)
    assert (await c.get("/api/tenants/in-progress")).json() == []
    assert (await c.post(f"/api/tenants/{ids['cc']}/suspend", {"reason": "欠费"})).is_success
    await _settle(world)

    async def page(query: str) -> tuple[list[str], int, dict[str, int]]:
        r = await c.get(f"/api/tenants?{query}")
        assert r.status_code == 200, r.text
        body = r.json()
        return [t["code"] for t in body["data"]], body["total"], body["counts"]

    everyone, total, counts = await page("limit=200")
    assert total == len(everyone) == counts["all"] and counts["suspended"] == 1
    assert counts["active"] == counts["all"] - 1 and counts["expiring"] == 1
    # 翻页：不重不漏
    pages = [(await page(f"limit=2&offset={i}"))[0] for i in range(0, total, 2)]
    assert [code for one in pages for code in one] == everyone
    # 搜索、筛选、按 id 取
    assert (await page("q=B"))[:2] == (["bb"], 1)
    assert (await page("state=expiring"))[:2] == (["bb"], 1)
    assert (await page("state=suspended"))[:2] == (["cc"], 1)
    assert (await page("state=suspended&q=aa"))[:2] == ([], 0)
    assert (await page(f"ids={ids['cc']}&ids={ids['aa']}"))[0] == ["aa", "cc"]
    assert (await c.get("/api/tenants?limit=500")).status_code == 422
    await c.close()


async def test_open_params_only_for_systems_that_take_tenants(world: World) -> None:
    c = await admin_console(world.ops)
    body = {
        "code": "xinghe",
        "name": "星河科技",
        "admin": {"account": "wangwu", "name": "王五", "email": "w@x.example"},
    }
    r = await c.post("/api/tenants", {**body, "params": {"usercenter": {}}})
    assert r.json()["code"] == "VALIDATION_FAILED"
    r = await c.post("/api/tenants", {**body, "quotas": {"beta": {"storage_bytes": 1}}})
    assert r.json()["code"] == "VALIDATION_FAILED", "beta 没有份额"
    await c.close()


async def test_a_rejected_open_leaves_nothing_behind(world: World) -> None:
    c = await admin_console(world.ops)
    await _open(c)
    r = await c.post(
        "/api/tenants",
        {
            "code": "xinghe",
            "name": "重名",
            "admin": {"account": "a.b", "name": "a", "email": "a@b.c"},
        },
    )
    assert r.json()["code"] == "TENANT_REJECTED" and "企业代码已存在" in r.json()["message"]
    async with get_sessionmaker()() as s:
        from atlas_opscenter.db.models import TenantOperation

        kinds = [o.kind for o in await s.scalars(select(TenantOperation))]
    assert kinds == ["OPEN"], "被拒绝的那次开通没有留下操作"
    await c.close()


async def test_a_failing_system_is_retried_with_the_same_key(world: World) -> None:
    c = await admin_console(world.ops)
    world.beta.fail["create"] = 1
    out = await _open(c)
    tid, op_id = out["tenant"]["id"], out["operation"]["id"]

    await _settle(world, 3)
    op = (await _uc_tenant(c, tid))["operations"][0]
    assert op["status"] == "RUNNING" and op["stuck"] is True
    # 左侧「进行中的操作」、列表上的标签：卡住的标出来
    [mine] = (await c.get("/api/tenants/in-progress")).json()
    assert (mine["id"], mine["name"]) == (tid, "星河科技")
    assert mine["operation"] == {"id": op_id, "kind": "OPEN", "stuck": True}
    listed = (await c.get("/api/tenants?q=xinghe")).json()["data"]
    assert [t["operation"]["stuck"] for t in listed] == [True]
    failed = next(s for s in op["steps"] if s["status"] == "FAILED")
    assert failed["system"] == "beta" and "暂时不可用" in failed["last_error"]
    # 有进行中的操作时不能再发起
    r = await c.post(f"/api/tenants/{tid}/suspend", {})
    assert r.json()["code"] == "OPERATION_RUNNING"

    # 立即重做：不等退避
    assert (await c.post(f"/api/operations/{op_id}/retry")).status_code == 200
    await _settle(world)
    assert (await _uc_tenant(c, tid))["operations"][0]["status"] == "DONE"
    assert [a for a, _ in world.beta.calls] == ["create", "create"]
    # 重做用的是同一个幂等键
    assert world.beta.idempotency[0] == world.beta.idempotency[1]
    await c.close()


async def test_a_rejected_step_backs_off_longer_and_is_marked(world: World) -> None:
    c = await admin_console(world.ops)
    world.alpha.reject.add("create")
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    step = next(
        s for s in (await _uc_tenant(c, tid))["operations"][0]["steps"] if s["system"] == "alpha"
    )
    assert step["status"] == "FAILED" and step["rejected"] is True
    wait = datetime.fromisoformat(step["next_attempt_at"]) - datetime.now(UTC)
    assert wait > timedelta(minutes=4), "被拒绝的退避更长"
    world.alpha.reject.clear()
    await _due_now()
    await _settle(world)
    assert (await _uc_tenant(c, tid))["operations"][0]["status"] == "DONE"
    await c.close()


# ───────────────────────────── 停用、恢复、关闭


async def test_suspend_and_resume_only_touch_the_user_center(world: World) -> None:
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    calls = (list(world.alpha.calls), list(world.beta.calls))

    r = await c.post(f"/api/tenants/{tid}/suspend", {"reason": "欠费"})
    assert r.status_code == 202, r.text
    assert [(s["system"], s["action"]) for s in r.json()["steps"]] == [("usercenter", "BLOCK")]
    await _settle(world)
    assert (await _uc_tenant(c, tid))["tenant"]["status"] == "suspended"

    r = await c.post(f"/api/tenants/{tid}/resume")
    assert [(s["system"], s["action"]) for s in r.json()["steps"]] == [("usercenter", "UNBLOCK")]
    await _settle(world)
    assert (await _uc_tenant(c, tid))["tenant"]["status"] == "active"
    # 业务系统不知道租户状态：停用、恢复都没调它们
    assert (world.alpha.calls, world.beta.calls) == calls
    await c.close()


async def test_close_only_a_suspended_tenant_and_delete_until_nothing_is_left(
    world: World,
) -> None:
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    r = await c.post(f"/api/tenants/{tid}/close", {"confirm_code": "xinghe"})
    assert r.json()["code"] == "TENANT_NOT_SUSPENDED"
    await c.post(f"/api/tenants/{tid}/suspend", {})
    await _settle(world)
    r = await c.post(f"/api/tenants/{tid}/close", {"confirm_code": "nope"})
    assert r.json()["code"] == "CONFIRM_MISMATCH"

    world.alpha.purge_batches = 3
    r = await c.post(f"/api/tenants/{tid}/close", {"confirm_code": "XINGHE"})
    assert r.status_code == 202, r.text
    assert [(s["system"], s["action"]) for s in r.json()["steps"]] == [
        ("alpha", "DELETE"),
        ("beta", "DELETE"),
        ("usercenter", "DELETE_TENANT"),
    ]
    await _settle(world)
    assert [a for a, _ in world.alpha.calls].count("delete") == 3
    # 用户中心最后删：租户没了，运营库里的操作记录还在（带企业代码快照）
    assert (await c.get(f"/api/tenants/{tid}")).status_code == 404
    async with get_sessionmaker()() as s:
        steps = list(await s.scalars(select(OperationStep).where(OperationStep.action == "DELETE")))
    alpha_step = next(st for st in steps if st.system == "alpha")
    assert alpha_step.status == "DONE" and alpha_step.result == {"deleted": {"rows": 30}}
    await c.close()


async def test_a_long_close_stays_with_one_instance(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """★ 关闭租户要删很多批，加起来比一个租约长：做的实例每步续租，别的实例中途不接手。"""
    monkeypatch.setattr("atlas_opscenter.tenants._instance", lambda: "pod-b:1")
    other = OperationSweeper(get_sessionmaker(), world.sweeper._runner, 0.5)
    world.sweeper._lease = timedelta(seconds=0.5)
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    await c.post(f"/api/tenants/{tid}/suspend", {})
    await _settle(world)
    world.alpha.purge_batches, world.alpha.purge_takes_s = 8, 0.15
    r = await c.post(f"/api/tenants/{tid}/close", {"confirm_code": "xinghe"})
    assert r.status_code == 202, r.text

    working = asyncio.create_task(world.sweeper.tick())
    took_over = 0
    await asyncio.sleep(0.1)
    while not working.done():
        took_over += await other.tick()
        await asyncio.sleep(0.05)
    assert await working == 1 and took_over == 0
    assert [a for a, _ in world.alpha.calls].count("delete") == 8, "每批只删一次"
    async with get_sessionmaker()() as s:
        rows = list(await s.scalars(select(TenantOperation).where(TenantOperation.kind == "CLOSE")))
    assert [(o.status, o.lease_owner, o.lease_until) for o in rows] == [("DONE", None, None)]
    await c.close()


async def test_steps_planned_before_the_upgrade_still_finish(world: World) -> None:
    """升级前排好、还没做完的步骤（停用时挂起各系统、关闭时 purge）照新契约做完。"""
    from uuid import uuid4

    from atlas_base import utcnow
    from atlas_opscenter.db.models import TenantOperation

    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    op_uuid = uuid4()
    async with get_sessionmaker()() as s:
        s.add(
            TenantOperation(
                operation_uuid=op_uuid,
                tenant_uuid=tid,
                tenant_code="xinghe",
                kind="SUSPEND",
                status="RUNNING",
            )
        )
        for seq, (system, action) in enumerate(
            [("alpha", "SUSPEND"), ("alpha", "PURGE"), ("beta", "INSTALL_SKILLS")], start=1
        ):
            s.add(
                OperationStep(
                    step_uuid=uuid4(),
                    operation_uuid=op_uuid,
                    seq=seq,
                    system=system,
                    action=action,
                    status="PENDING",
                    attempts=0,
                    next_attempt_at=utcnow(),
                    rejected=False,
                )
            )
        await s.commit()
    before = len(world.alpha.calls)
    await _settle(world)
    op = next(o for o in (await _uc_tenant(c, tid))["operations"] if o["id"] == str(op_uuid))
    assert op["status"] == "DONE"
    assert [a for a, _ in world.alpha.calls[before:]] == ["delete"], "挂起不再调业务系统"
    assert world.beta.created[tid] == {}, "装默认技能（旧步骤）照新契约调创建"
    await c.close()


# ───────────────────────────── 补建


async def test_backfill_creates_a_new_system_for_every_existing_tenant(world: World) -> None:
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    world.beta.calls.clear()
    world.beta.created.clear()

    r = await c.post("/api/systems/beta/backfill")
    assert r.status_code == 202, r.text
    tenants = (await c.get("/api/tenants")).json()["data"]
    assert r.json() == {"started": len(tenants), "skipped": []}
    await _settle(world)
    assert set(world.beta.created) == {t["id"] for t in tenants} and tid in world.beta.created
    # 还有进行中操作的租户跳过，别的照补
    await _open(c, "xinyue")
    r = await c.post("/api/systems/beta/backfill")
    assert r.json() == {"started": len(tenants), "skipped": ["xinyue"]}
    await _settle(world)
    # 只接租户的系统能补建；用户中心不行
    r = await c.post("/api/systems/usercenter/backfill")
    assert r.json()["code"] == "VALIDATION_FAILED"
    await c.close()


# ───────────────────────────── 系统代理、到期


async def test_proxy_passes_the_allowlist_only_and_audits_writes(world: World) -> None:
    c = await admin_console(world.ops)
    systems = {s["code"]: s for s in (await c.get("/api/systems")).json()}
    assert systems["alpha"]["capabilities"] == ["capacity", "lifecycle"]
    r = await c.get("/api/systems/usercenter/proxy/apps")
    assert r.status_code == 200 and any(a["is_builtin"] for a in r.json())
    r = await c.post("/api/systems/usercenter/proxy/apps", {"name": "客户管理", "code": "crm"})
    assert r.status_code == 201 and r.json()["app_secret"]
    assert (await c.get("/api/systems/alpha/proxy/capacity")).json() == {
        "usage": {"storage_bytes": 1}
    }
    # 建租户、创建、删除、挡住不能从代理绕过租户操作
    for method, path in (
        ("POST", "/api/systems/usercenter/proxy/tenants"),
        ("DELETE", "/api/systems/usercenter/proxy/tenants/00000000-0000-0000-0000-000000000001"),
        (
            "POST",
            "/api/systems/usercenter/proxy/tenants/00000000-0000-0000-0000-000000000001/block",
        ),
        ("PUT", "/api/systems/alpha/proxy/tenants/00000000-0000-0000-0000-000000000001"),
        ("DELETE", "/api/systems/alpha/proxy/tenants/00000000-0000-0000-0000-000000000001"),
    ):
        r = await c.send(method, path, {})
        assert r.status_code == 403 and r.json()["code"] == "NOT_ALLOWED", (method, path)
    # ★ 点段绕白名单：/apps/../tenants 会被 httpx 规整成 /tenants，带着运营签名直达白名单外的
    #   接口。客户端发 %2e%2e（httpx 不规整编码过的点），进路由时解码成 ..
    # ★ ? # 同理：..%23 解码成 ..#，httpx 把 # 之后当片段，发出去的是 /ops/v1；
    #   %252f 解码一次是 %2f，匹配时是一段、发出去被当成 /
    for method, path in (
        ("POST", "/api/systems/usercenter/proxy/apps/%2e%2e/tenants"),
        ("GET", "/api/systems/alpha/proxy/capacity/%2e%2e/tenant-states"),
        ("POST", "/api/systems/usercenter/proxy/apps/..%23"),
        ("GET", "/api/systems/usercenter/proxy/apps/..%3fx"),
        ("GET", "/api/systems/usercenter/proxy/apps/..%252f..%252ftenants"),
    ):
        r = await c.send(method, path, {})
        assert r.status_code == 422 and r.json()["code"] == "BAD_PATH", (method, path)
    async with get_sessionmaker()() as s:
        rows = list(await s.scalars(select(AuditEntry).where(AuditEntry.action == "system.post")))
    assert [r.target for r in rows] == ["usercenter /apps"]
    assert "app_secret" not in str(rows[0].detail)
    await c.close()


async def test_paths_with_non_ascii_characters_pass_the_signature(world: World) -> None:
    """★ 签名两边的路径编码要一致：业务系统验的是解码后的路径。原先签编码后的 raw_path，
    路径里有中文、空格时一律 401。"""
    reply = await world.ops.state.ops_client.request(
        "alpha", "GET", "/echo/技能 市场", params={"q": "名 字"}, stamp=stamp_of(None, "测试")
    )
    assert reply.status == 200, reply.body
    assert reply.json() == {"rest": "技能 市场", "query": {"q": "名 字"}}


def test_only_paths_httpx_sends_unchanged_are_forwarded() -> None:
    for path in ("/apps", "/configs/技能 市场", "/apps/100%"):
        assert sent_as_is(path), path
    for path in (
        "/apps/..",
        "/apps/../tenants",
        "/apps/..#",
        "/apps/..?x",
        "/apps/x?",
        "/apps/..%2f..%2ftenants",
        "/apps/x\n",
    ):
        assert not sent_as_is(path), path


async def test_expiry_does_not_start_a_suspend(world: World) -> None:
    """到期不另外发起停用：用户中心把到期算作挡住（登录不了、取权限一律无权限）。"""
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    assert (await c.send("PATCH", f"/api/tenants/{tid}", {"expires_at": past})).status_code == 200
    detail = await _uc_tenant(c, tid)
    assert detail["tenant"]["usable"] is False
    assert [o["kind"] for o in detail["operations"]] == ["OPEN"]
    await c.close()


# ───────────────────────────── 新租户初始化（c4-model/opscenter/design-tenant-setup.html）


def test_system_order_follows_after_and_keeps_registry_order() -> None:
    from atlas_opscenter.gateway import SystemEntry
    from atlas_opscenter.order import SystemOrder

    def e(code: str, *after: str) -> SystemEntry:
        return SystemEntry(code, code, frozenset(), "M", tuple(after))

    order = SystemOrder([e("uc"), e("atlas", "model"), e("kb"), e("skill"), e("model"), e("tf")])
    life = ["atlas", "kb", "skill", "model", "tf"]
    # 只把 Atlas 挪到模型平台之后，其余保持登记顺序
    assert order.for_create(life) == ["kb", "skill", "model", "atlas", "tf"]
    # 删除：依赖别人的先删（Atlas 在模型平台之前），其余同样保持登记顺序
    assert order.for_delete(life) == ["atlas", "kb", "skill", "model", "tf"]
    with __import__("pytest").raises(ValueError, match="没登记"):
        SystemOrder([e("a", "nope")])
    with __import__("pytest").raises(ValueError, match="有环"):
        SystemOrder([e("a", "b"), e("b", "a")])


async def test_open_passes_setup_switches_and_keeps_each_items_result(world: World) -> None:
    world.beta.setup_items = [
        {"code": "defaults", "name": "默认数据", "default_on": True},
        {"code": "extra", "name": "可选项", "default_on": False},
    ]
    from atlas_opscenter.setup import SetupCatalog

    SetupCatalog.forget()
    c = await admin_console(world.ops)
    # 汇总：只有 beta 有初始化项（alpha 有接口、清单为空）；按开通的先后排
    items = (await c.get("/api/setup/items")).json()
    assert [(i["system"], i["code"], i["default_on"]) for i in items["items"]] == [
        ("beta", "defaults", True),
        ("beta", "extra", False),
    ]
    assert items["unavailable"] == []
    # 不认识的项拒绝
    bad = await c.post(
        "/api/tenants",
        {
            "code": "bad",
            "name": "坏",
            "admin": {"account": "a", "name": "a", "email": "a@b.example"},
            "setup": {"beta": {"nope": True}},
        },
    )
    assert bad.status_code == 422 and "nope" in bad.json()["message"]

    out = await _open(c, setup={"beta": {"extra": True}})
    tid = out["tenant"]["id"]
    await _settle(world)
    # 开通时补全成每一项都写明：没勾的取默认值
    assert world.beta.created[tid]["setup"] == {"defaults": True, "extra": True}
    assert world.alpha.created[tid]["setup"] == {}
    op = (await _uc_tenant(c, tid))["operations"][0]
    beta_step = next(s for s in op["steps"] if s["system"] == "beta")
    assert beta_step["result"]["setup"] == [
        {"item": "defaults", "status": "DONE", "note": "好了"},
        {"item": "extra", "status": "DONE", "note": "好了"},
    ]

    # 补做初始化：只调选中项所在的系统、只带这几项的开关；企业基本信息现问用户中心
    world.alpha.calls.clear()
    r = await c.post(f"/api/tenants/{tid}/setup", {"setup": {"beta": {"defaults": True}}})
    assert r.status_code == 202, r.text
    assert r.json()["kind"] == "SETUP"
    assert [(s["system"], s["action"]) for s in r.json()["steps"]] == [("beta", "CREATE")]
    await _settle(world)
    body = world.beta.created[tid]
    assert body["setup"] == {"defaults": True} and body["params"] == {}
    assert body["basics"]["admin_uuid"] == out["admin"]["id"]
    assert world.alpha.calls == []
    op = next(o for o in (await _uc_tenant(c, tid))["operations"] if o["kind"] == "SETUP")
    assert op["status"] == "DONE"
    assert op["steps"][0]["result"]["setup"] == [
        {"item": "defaults", "status": "ALREADY", "note": "好了"}
    ]
    # 一项都没选：拒绝；系统租户不做初始化
    r = await c.post(f"/api/tenants/{tid}/setup", {"setup": {"beta": {"defaults": False}}})
    assert r.status_code == 422
    sys_tenant = next(t for t in (await c.get("/api/tenants")).json()["data"] if t["is_system"])
    r = await c.post(
        f"/api/tenants/{sys_tenant['id']}/setup", {"setup": {"beta": {"defaults": True}}}
    )
    assert r.status_code == 409 and r.json()["code"] == "SYSTEM_TENANT"
    await c.close()


def test_model_market_proxy_lets_param_styles_through() -> None:
    """参数写法（模型平台的 /ops/v1/param-styles）跟模型市场同一个能力：能看、能改，删要 Owner。"""
    from atlas_opscenter.gateway import Capability, SystemEntry, owner_only, proxy_rule

    entry = SystemEntry(
        code="modelgateway",
        name="模型平台",
        capabilities=frozenset({Capability.MODEL_MARKET}),
        module_code="OpsModel",
        address=lambda: "http://mg.invalid",
    )
    assert proxy_rule(entry, "GET", "/param-catalog")
    assert not proxy_rule(entry, "POST", "/param-catalog")
    assert proxy_rule(entry, "POST", "/param-styles")
    assert proxy_rule(entry, "PUT", "/param-styles/kimi")
    assert not proxy_rule(entry, "PUT", "/param-styles/../market")
    assert owner_only(entry, "DELETE", "/param-styles/kimi")


def test_data_platform_is_registered_after_report() -> None:
    """数据平台：开通企业时排在报表平台后面、关闭时在它前面；页面能看批次、重跑、补数据，
    删不了东西，也碰不到别的运营接口。"""
    from atlas_opscenter.gateway import Capability, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    settings = OpsSettings(database_url=mock_pg.URL)
    registry = system_registry(settings)
    entry = registry.get("dataplatform")
    assert entry is not None and entry.has(Capability.DATA_PIPELINE)
    # 默认没有部署：开通、关闭企业、页面都当没有它
    assert not registry.with_capability(Capability.DATA_PIPELINE)
    settings.dataplatform_url = "http://dp:8140"
    codes = [e.code for e in registry.with_capability(Capability.LIFECYCLE)]
    assert codes.index("dataplatform") > codes.index("report")
    assert entry.after == ("report",)
    assert proxy_rule(entry, "GET", "/pipeline/overview")
    assert proxy_rule(entry, "POST", "/pipeline/runs/x/rerun")
    assert not proxy_rule(entry, "DELETE", "/pipeline/batches/x")
    assert not proxy_rule(entry, "GET", "/pipelines")
    report = registry.get("report")
    assert report is not None and not proxy_rule(report, "GET", "/pipeline/overview")
    # 只有可选的系统认「地址留空」：别的当配错，照样要调（调不通会说）
    settings.report_url = ""
    assert "report" in [e.code for e in registry.with_capability(Capability.LIFECYCLE)]


def test_monitoring_is_optional_and_only_owners_change_what_it_queries() -> None:
    """监控告警：没部署就当没有它。值班的人（读写）能静默、重发通知；改配置、试运行、改渠道
    要 Owner：一段 SQL 查得到所有企业的数。"""
    from atlas_opscenter.gateway import Capability, owner_only, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    settings = OpsSettings(database_url=mock_pg.URL)
    registry = system_registry(settings)
    entry = registry.get("monitoring")
    assert entry is not None and not entry.has(Capability.LIFECYCLE)
    assert not registry.with_capability(Capability.ALERTING)
    settings.monitoring_url = "http://monitoring:8150"
    assert [e.code for e in registry.with_capability(Capability.ALERTING)] == ["monitoring"]

    on_duty = [
        ("GET", "/monitoring/configs"),
        ("POST", "/monitoring/alerts/silence"),
        ("POST", "/monitoring/messages/x/retry"),
    ]
    owners = [
        ("POST", "/monitoring/configs"),
        ("PUT", "/monitoring/configs/x"),
        ("POST", "/monitoring/configs/x/publish"),
        ("DELETE", "/monitoring/channels/x"),
        ("POST", "/monitoring/preview"),
        ("POST", "/monitoring/check"),
    ]
    for method, path in on_duty + owners:
        assert proxy_rule(entry, method, path), path
        assert owner_only(entry, method, path) == ((method, path) in owners), path


def test_log_query_is_read_only() -> None:
    from atlas_opscenter.gateway import Capability, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    registry = system_registry(OpsSettings(database_url=mock_pg.URL))
    entry = registry.get("logquery")
    assert entry is not None and not entry.has(Capability.LIFECYCLE)
    assert not registry.with_capability(Capability.LOG_QUERY)
    assert proxy_rule(entry, "GET", "/logs/search")
    assert not proxy_rule(entry, "POST", "/logs/search")
    assert not proxy_rule(entry, "GET", "/logs/search/x")
    assert not proxy_rule(entry, "GET", "/monitoring/alerts")


def test_registry_comes_from_code_and_addresses_from_params() -> None:
    """有哪些系统、能力、开通顺序在代码里，地址是系统参数：改了下一次调用就用新地址；
    运营中心自己走本机回环（Demo 式代码排查 2026-12-17 #10）。"""
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import SYSTEMS, system_registry

    settings = OpsSettings(database_url=mock_pg.URL, http_port=8199)
    registry = system_registry(settings)
    assert [e.code for e in registry.all()] == [s.code for s in SYSTEMS]
    me, atlas = registry.get("opscenter"), registry.get("atlas")
    assert me is not None and atlas is not None
    assert registry.user_center.base_url == "http://127.0.0.1:8030"
    assert me.base_url == "http://127.0.0.1:8199"
    assert atlas.after == ("modelgateway", "skill", "mcpgateway")
    # LiveParams 把运营中心里改的值写回这个字段
    settings.atlas_url = "http://atlas-server.atlas-system.svc.cluster.local:8000/"
    assert atlas.base_url == "http://atlas-server.atlas-system.svc.cluster.local:8000"


async def test_own_params_api_takes_only_own_key(world: World) -> None:
    """运营中心自己的系统参数接口：和别的系统一样经系统代理来，只认自己那把运营密钥。"""
    import httpx
    from atlas_opsapi import sign
    from conftest import KEYS

    path = "/ops/v1/configs"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.ops), base_url="http://ops"
    ) as c:
        mine = await c.get(path, headers=sign(KEYS["opscenter"].encode(), "GET", path))
        assert mine.status_code == 200, mine.text
        other = await c.get(path, headers=sign(KEYS["alpha"].encode(), "GET", path))
        assert other.status_code == 401


def test_the_rule_says_which_module_a_proxied_request_belongs_to() -> None:
    """改租户的名额、开通应用是租户模块的事；同一个系统的别的接口是它自己的模块。"""
    from atlas_opscenter.access import ModuleCatalog
    from atlas_opscenter.gateway import proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    registry = system_registry(OpsSettings(database_url=mock_pg.URL))
    catalog = ModuleCatalog(registry)
    uc = registry.get("usercenter")
    assert uc is not None
    tenant = "0197c1a0-0000-7000-8000-000000000001"

    def module(method: str, path: str) -> str:
        rule = proxy_rule(uc, method, path)
        assert rule is not None, path
        return catalog.for_proxy(uc, rule).code

    own = catalog.of_system("usercenter").code
    assert module("GET", "/tenants") == catalog.tenant().code
    assert module("PATCH", f"/tenants/{tenant}") == catalog.tenant().code
    assert module("PUT", f"/tenants/{tenant}/apps/{tenant}") == catalog.tenant().code
    assert module("GET", "/apps") == own != catalog.tenant().code
    assert module("DELETE", "/roles/x") == own
