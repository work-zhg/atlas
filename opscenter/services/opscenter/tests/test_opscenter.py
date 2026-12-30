from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import mock_pg
import pytest
from atlas_opscenter.db.models import AuditEntry, OperationStep, TenantOperation
from atlas_opscenter.db.session import get_sessionmaker
from atlas_opscenter.gateway import CallFailed, sent_as_is, stamp_of
from atlas_opscenter.tenants import OperationSweeper, backoff
from conftest import ALL_MODULES, Console, World, admin_console, operator, system_tenant, uc_user
from sqlalchemy import select, update


def test_backoff_stays_at_the_cap_however_often_it_failed() -> None:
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


async def _uc_tenant(c: Console, tenant_id: str, *, locale: str = "zh-CN") -> dict[str, Any]:
    r = await c.get(f"/api/tenants/{tenant_id}", headers={"Accept-Language": locale})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def _busy(c: Console) -> list[dict[str, Any]]:
    rows = (await c.get("/api/tenants")).json()["data"]
    return [t for t in rows if t["operation"]]


async def _settle(world: World, rounds: int = 10) -> None:
    for _ in range(rounds):
        await world.sweeper.tick()


async def _due_now() -> None:
    async with get_sessionmaker()() as s:
        await s.execute(
            update(OperationStep)
            .where(OperationStep.status == "FAILED")
            .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()


async def test_without_gateway_identity_is_401_and_other_tenants_are_403(world: World) -> None:
    assert (await Console(world.ops).get("/api/me")).json()["code"] == "NOT_LOGGED_IN"
    await world.ops.state.catalog_sync.run()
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
    app = (
        await c.post("/api/systems/usercenter/proxy/apps", {"name": "客户管理", "code": "crm"})
    ).json()
    r = await c.post(f"/api/systems/usercenter/proxy/apps/{app['app']['id']}/rotate-secret")
    assert r.json()["code"] == "MODULE_FORBIDDEN"
    r = await boss.post(f"/api/systems/usercenter/proxy/apps/{app['app']['id']}/rotate-secret")
    assert r.status_code == 200, r.text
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
    await sync.run()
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
    assert world.alpha.created[tid]["params"] == quota
    assert world.beta.created[tid]["params"] == {"flag": True}
    assert world.alpha.created[tid]["basics"]["admin_account"] == "wangwu"
    assert world.alpha.created[tid]["basics"]["admin_uuid"] == out["admin"]["id"]
    assert world.alpha.created[tid]["setup"] == {}
    detail = await _uc_tenant(c, tid)
    assert detail["tenant"]["code"] == "xinghe" and detail["tenant"]["status"] == "active"
    assert detail["operations"][0]["status"] == "DONE"
    async with get_sessionmaker()() as s:
        rows = list(await s.scalars(select(AuditEntry).where(AuditEntry.action == "tenant.open")))
    assert len(rows) == 1 and rows[0].result == "OK"
    assert out["temp_password"] not in str(rows[0].detail)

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
    assert len(await _busy(c)) == 3
    await _settle(world)
    assert await _busy(c) == []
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
    pages = [(await page(f"limit=2&offset={i}"))[0] for i in range(0, total, 2)]
    assert [code for one in pages for code in one] == everyone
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
    assert r.json()["code"] == "VALIDATION_FAILED", "beta 没有配额"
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
    [mine] = await _busy(c)
    assert (mine["id"], mine["name"]) == (tid, "星河科技")
    done = sum(s["status"] == "DONE" for s in op["steps"])
    assert 0 < done < len(op["steps"])
    assert mine["operation"] == {
        "id": op_id,
        "kind": "OPEN",
        "stuck": True,
        "done": done,
        "total": len(op["steps"]),
    }
    failed = next(s for s in op["steps"] if s["status"] == "FAILED")
    assert failed["system"] == "beta" and "暂时不可用" in failed["last_error"]
    r = await c.post(f"/api/tenants/{tid}/suspend", {})
    assert r.json()["code"] == "OPERATION_RUNNING"

    assert (await c.post(f"/api/operations/{op_id}/retry")).status_code == 200
    await _settle(world)
    assert (await _uc_tenant(c, tid))["operations"][0]["status"] == "DONE"
    assert [a for a, _ in world.beta.calls] == ["create", "create"]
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
    assert (await c.get(f"/api/tenants/{tid}")).json()["tenant"]["status"] == "closed"
    async with get_sessionmaker()() as s:
        steps = list(await s.scalars(select(OperationStep).where(OperationStep.action == "DELETE")))
    alpha_step = next(st for st in steps if st.system == "alpha")
    assert alpha_step.status == "DONE" and alpha_step.result == {"deleted": {"rows": 30}}
    await c.close()


async def test_a_long_close_stays_with_one_instance(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    await _open(c, "xinyue")
    r = await c.post("/api/systems/beta/backfill")
    assert r.json() == {"started": len(tenants), "skipped": ["xinyue"]}
    await _settle(world)
    r = await c.post("/api/systems/usercenter/backfill")
    assert r.json()["code"] == "VALIDATION_FAILED"
    await c.close()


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
    c = await admin_console(world.ops)
    tid = (await _open(c))["tenant"]["id"]
    await _settle(world)
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    assert (await c.send("PATCH", f"/api/tenants/{tid}", {"expires_at": past})).status_code == 200
    detail = await _uc_tenant(c, tid)
    assert detail["tenant"]["usable"] is False
    assert [o["kind"] for o in detail["operations"]] == ["OPEN"]
    await c.close()


def test_system_order_follows_after_and_keeps_registry_order() -> None:
    from atlas_opscenter.gateway import SystemEntry
    from atlas_opscenter.order import SystemOrder

    def e(code: str, *after: str) -> SystemEntry:
        return SystemEntry(code, code, frozenset(), "M", tuple(after))

    order = SystemOrder([e("uc"), e("atlas", "model"), e("kb"), e("skill"), e("model"), e("tf")])
    life = ["atlas", "kb", "skill", "model", "tf"]
    assert order.for_create(life) == ["kb", "skill", "model", "atlas", "tf"]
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
    items = (await c.get("/api/setup/items")).json()
    assert [(i["system"], i["code"], i["default_on"]) for i in items["items"]] == [
        ("beta", "defaults", True),
        ("beta", "extra", False),
    ]
    assert items["unavailable"] == []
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
    assert world.beta.created[tid]["setup"] == {"defaults": True, "extra": True}
    assert world.alpha.created[tid]["setup"] == {}
    op = (await _uc_tenant(c, tid))["operations"][0]
    beta_step = next(s for s in op["steps"] if s["system"] == "beta")
    assert beta_step["result"]["setup"] == [
        {"item": "defaults", "status": "DONE", "note": "好了"},
        {"item": "extra", "status": "DONE", "note": "好了"},
    ]
    english = (await _uc_tenant(c, tid, locale="en-US"))["operations"][0]
    shown = next(s for s in english["steps"] if s["system"] == "beta")["result"]["setup"]
    assert [o["note"] for o in shown] == ["All set", "All set"]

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
    r = await c.post(f"/api/tenants/{tid}/setup", {"setup": {"beta": {"defaults": False}}})
    assert r.status_code == 422
    sys_tenant = next(t for t in (await c.get("/api/tenants")).json()["data"] if t["is_system"])
    r = await c.post(
        f"/api/tenants/{sys_tenant['id']}/setup", {"setup": {"beta": {"defaults": True}}}
    )
    assert r.status_code == 409 and r.json()["code"] == "SYSTEM_TENANT"
    await c.close()


def test_model_market_proxy_lets_param_styles_through() -> None:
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
    from atlas_opscenter.gateway import Capability, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    settings = OpsSettings(database_url=mock_pg.URL)
    registry = system_registry(settings)
    entry = registry.get("dataplatform")
    assert entry is not None and entry.has(Capability.DATA_PIPELINE)
    assert not registry.with_capability(Capability.DATA_PIPELINE)
    settings.dataplatform_url = "http://dp:8140"
    codes = [e.code for e in registry.with_capability(Capability.LIFECYCLE)]
    assert codes.index("dataplatform") > codes.index("report")
    assert entry.after == ("report", "monitoring")
    assert registry.order.for_create(["dataplatform", "report"]) == ["report", "dataplatform"]
    assert proxy_rule(entry, "GET", "/pipeline/overview")
    assert proxy_rule(entry, "POST", "/pipeline/runs/x/rerun")
    assert not proxy_rule(entry, "DELETE", "/pipeline/batches/x")
    assert not proxy_rule(entry, "GET", "/pipelines")
    report = registry.get("report")
    assert report is not None and not proxy_rule(report, "GET", "/pipeline/overview")
    settings.report_url = ""
    assert "report" in [e.code for e in registry.with_capability(Capability.LIFECYCLE)]


def test_monitoring_is_optional_and_only_owners_change_what_it_queries() -> None:
    from atlas_opscenter.gateway import Capability, owner_only, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    settings = OpsSettings(database_url=mock_pg.URL)
    registry = system_registry(settings)
    entry = registry.get("monitoring")
    assert entry is not None and entry.has(Capability.LIFECYCLE)
    assert not registry.with_capability(Capability.ALERTING)
    assert "monitoring" not in [e.code for e in registry.with_capability(Capability.LIFECYCLE)]
    settings.monitoring_url = "http://monitoring:8150"
    opened = registry.order.for_create(["dataplatform", "monitoring", "report"])
    assert opened == ["report", "monitoring", "dataplatform"], "数据平台要往它们两个那里登记账号"
    assert [e.code for e in registry.with_capability(Capability.ALERTING)] == ["monitoring"]

    on_duty = [
        ("GET", "/monitoring/configs"),
        ("GET", "/monitoring/business/usage"),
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


def test_only_owners_stop_a_key_destroy_it_or_change_the_params_of_kms() -> None:
    from atlas_opscenter.access import required_level
    from atlas_opscenter.gateway import Capability, owner_only, proxy_rule
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.systems import system_registry

    registry = system_registry(OpsSettings(database_url=mock_pg.URL))
    kms, skill = registry.get("kms"), registry.get("skill")
    assert kms is not None and skill is not None and not kms.has(Capability.LIFECYCLE)
    key = "/keys/0197c1a0-0000-7000-8000-000000000001"

    editors = [
        ("POST", "/keys"),
        ("PATCH", key),
        ("PUT", f"{key}/callers"),
        ("POST", f"{key}/rotate"),
        ("POST", f"{key}/versions/1/disable"),
        ("POST", f"{key}/versions/1/enable"),
    ]
    owners = [
        ("POST", f"{key}/disable"),
        ("POST", f"{key}/enable"),
        ("POST", f"{key}/versions/1/schedule-destroy"),
        ("POST", f"{key}/versions/1/cancel-destroy"),
        ("POST", "/root/rewrap"),
        ("PUT", "/configs/key.rotation_days"),
        ("POST", "/configs/key.rotation_days/rollback"),
    ]
    for method, path in editors + owners:
        assert proxy_rule(kms, method, path), path
        assert owner_only(kms, method, path) == ((method, path) in owners), path
    for path in ("/keys", key, "/root", "/configs"):
        assert proxy_rule(kms, "GET", path) and not proxy_rule(skill, "GET", "/keys")
    for path in ("/encrypt", "/decrypt", "/audit", "/keysx"):
        assert not proxy_rule(kms, "POST", path), path
    assert required_level(kms, "PUT", "/configs/x").code == "OWNER"
    assert required_level(skill, "PUT", "/configs/x").code == "WRITE"


def test_registry_comes_from_code_and_addresses_from_params() -> None:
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
    settings.atlas_url = "http://atlas-server.atlas-system.svc.cluster.local:8000/"
    assert atlas.base_url == "http://atlas-server.atlas-system.svc.cluster.local:8000"


async def test_own_params_api_takes_only_own_key(world: World) -> None:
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


async def test_a_retried_open_gives_up_when_the_code_went_to_another_company(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = await admin_console(world.ops)
    client = world.ops.state.ops_client
    real = client.call
    lost = {"n": 0}

    async def flaky(system: str, method: str, path: str, *a: Any, **kw: Any) -> Any:
        if method == "POST" and path == "/tenants" and not lost["n"]:
            lost["n"] += 1
            raise CallFailed(system, "连不上（ReadTimeout）", retryable=True)
        return await real(system, method, path, *a, **kw)

    monkeypatch.setattr(client, "call", flaky)
    admin = {"account": "wangwu", "name": "王五", "email": "wangwu@xinghe.example"}
    r = await c.post("/api/tenants", {"code": "xinghe", "name": "先来的", "admin": admin})
    assert r.status_code == 202, r.text
    first = r.json()["operation"]["id"]
    second = await _open(c)
    await _due_now()
    await _settle(world)

    async with get_sessionmaker()() as s:
        ops = {str(o.operation_uuid): o.status for o in await s.scalars(select(TenantOperation))}
    assert ops == {first: "VOID", second["operation"]["id"]: "DONE"}
    names = [t["name"] for t in (await c.get("/api/tenants")).json()["data"]]
    assert "先来的" not in names and "星河科技" in names
    await c.close()
