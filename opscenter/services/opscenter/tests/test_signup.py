from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from atlas_opscenter.db.models import (
    AuditEntry,
    OperationStep,
    SignupCounter,
    SignupRecord,
    TenantOperation,
)
from atlas_opscenter.db.session import get_sessionmaker
from atlas_opscenter.gateway import CallFailed
from conftest import Console, World, admin_console, operator
from sqlalchemy import func, select, update

STRONG = "Passw0rd!"


def _public(world: World, ip: str = "203.0.113.7") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.ops),
        base_url="http://ops",
        headers={"X-Forwarded-For": ip},
    )


def _form(code: str = "xinghe", password: str = STRONG, **extra: Any) -> dict[str, Any]:
    return {
        "company_name": "星河科技",
        "code": code,
        "admin_name": "张三",
        "account": "zhangsan",
        "password": password,
        "accept_terms": True,
        **extra,
    }


async def _open_signup(boss: Console, **changes: Any) -> dict[str, Any]:
    r = await boss.post("/api/systems/usercenter/proxy/apps", {"name": "Atlas", "code": "atlas"})
    assert r.status_code == 201, r.text
    app_id = r.json()["app"]["id"]
    r = await boss.post(
        f"/api/systems/usercenter/proxy/apps/{app_id}/roles",
        {"name": "管理员", "code": "ATLAS_ADMIN"},
    )
    role = r.json()["id"]
    r = await boss.send(
        "PATCH", f"/api/systems/usercenter/proxy/apps/{app_id}", {"tenant_admin_role_id": role}
    )
    assert r.status_code == 200, r.text
    current = (await boss.get("/api/signup/settings")).json()
    body = {
        "enabled": True,
        "plan": {
            "max_users": 5,
            "valid_days": 30,
            "quotas": {"alpha": {"storage_bytes": 1024}},
            "install_default_skills": True,
        },
        "version": current["version"],
        **changes,
    }
    r = await boss.send("PUT", "/api/signup/settings", body)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def _uc_login(code: str, account: str, password: str) -> httpx.Response:
    from atlas_usercenter.api.app import create_app as uc_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=uc_app()), base_url="http://uc"
    ) as c:
        return await c.post(
            "/api/v1/auth/login", json={"account": account, "password": password, "tenant": code}
        )


async def _settle(world: World, rounds: int = 10) -> None:
    for _ in range(rounds):
        await world.sweeper.tick()


async def _count(model: Any) -> int:
    async with get_sessionmaker()() as s:
        return int(await s.scalar(select(func.count()).select_from(model)) or 0)


async def test_closed_by_default(world: World) -> None:
    async with _public(world) as c:
        assert (await c.get("/api/v1/signup/status")).json() == {
            "enabled": False,
            "terms_url": None,
        }
        r = await c.post("/api/v1/signup", json=_form())
        assert (r.status_code, r.json()["code"]) == (403, "SIGNUP_CLOSED")
        r = await c.get("/api/v1/signup/codes/xinghe")
        assert (r.status_code, r.json()["code"]) == (403, "SIGNUP_CLOSED")


async def test_signup_opens_a_tenant_by_the_plan(world: World) -> None:
    boss = await admin_console(world.ops)
    settings = await _open_signup(boss, terms_url="/terms")
    assert settings["version"] == 2 and "alpha" in settings["builtin_reserved_codes"]

    async with _public(world) as c:
        assert (await c.get("/api/v1/signup/status")).json() == {
            "enabled": True,
            "terms_url": "/terms",
        }
        check = (await c.get("/api/v1/signup/codes/xinghe")).json()
        assert check == {"code": "xinghe", "available": True, "reason": None}
        for code in ("admin", "alpha", "1bad"):
            assert (await c.get(f"/api/v1/signup/codes/{code}")).json()["available"] is False
        r = await c.post("/api/v1/signup", json=_form(accept_terms=False))
        assert r.json()["code"] == "TERMS_NOT_ACCEPTED"
        r = await c.post(
            "/api/v1/signup",
            json=_form(apps=["evil"], max_users=999, quotas={"alpha": {"storage_bytes": 1 << 40}}),
        )
        assert r.status_code == 201, r.text
        out = r.json()
        assert out["status"] == "READY" and out["tenant_code"] == "xinghe"
        assert out["receipt"].startswith("rcp_")
        taken = (await c.get("/api/v1/signup/codes/xinghe")).json()
        assert taken["available"] is False and "占用" in taken["reason"]

    r = await _uc_login("xinghe", "zhangsan", STRONG)
    assert r.status_code == 200 and r.json()["must_change_password"] is False, r.text

    await _settle(world)
    tenants = {t["code"]: t for t in (await boss.get("/api/tenants")).json()["data"]}
    t = tenants["xinghe"]
    assert t["source"] == "SIGNUP" and t["max_users"] == 5
    expires = datetime.fromisoformat(t["expires_at"])
    assert timedelta(days=29) < expires - datetime.now(UTC) <= timedelta(days=30)
    assert world.alpha.created[t["id"]]["params"] == {"storage_bytes": 1024}
    assert t["id"] in world.beta.created
    async with _public(world) as c:
        r = await c.post("/api/v1/signup/result", json={"receipt": out["receipt"]})
        assert r.json() == {"status": "DONE", "tenant_code": "xinghe"}
        r = await c.post("/api/v1/signup/result", json={"receipt": "rcp_nope"})
        assert r.status_code == 404

    async with get_sessionmaker()() as s:
        op = await s.scalar(select(TenantOperation).where(TenantOperation.tenant_code == "xinghe"))
        audits = list(await s.scalars(select(AuditEntry)))
        record = await s.scalar(select(SignupRecord))
    assert op is not None and op.initiator == "SIGNUP" and op.requested_by is None
    assert STRONG not in json.dumps(op.params)
    assert all(STRONG not in json.dumps(a.detail or {}) for a in audits)
    assert record is not None and record.ip == "203.0.113.7"
    assert record.receipt_hash != out["receipt"]

    records = (await boss.get("/api/signup/records")).json()
    assert [(x["tenant_code"], x["status"], x["ip"]) for x in records] == [
        ("xinghe", "DONE", "203.0.113.7")
    ]
    assert (await boss.get("/api/signup/records", params={"ip": "198.51.100.1"})).json() == []
    r = await boss.post(f"/api/tenants/{t['id']}/admin-password")
    assert (r.status_code, r.json()["code"]) == (409, "SIGNUP_TENANT")
    detail = (await boss.get(f"/api/tenants/{t['id']}")).json()
    assert detail["tenant"]["source"] == "SIGNUP"
    assert detail["operations"][0]["initiator"] == "SIGNUP"


async def test_rejected_signups_leave_nothing_but_still_count(world: World) -> None:
    boss = await admin_console(world.ops)
    await _open_signup(
        boss, limits={"checks_per_ip_minute": 2, "submits_per_ip_hour": 2, "signups_per_day": 1}
    )
    async with _public(world) as c:
        r = await c.post("/api/v1/signup", json=_form(password="short"))
        assert r.status_code == 422, r.text
        assert (r.json()["code"], r.json()["details"]["field"]) == ("PASSWORD_POLICY", "password")
        assert await _count(SignupRecord) == 0 and await _count(TenantOperation) == 0
        r = await c.post("/api/v1/signup", json=_form(code="platform"))
        assert (r.json()["code"], r.json()["details"]["field"]) == ("CODE_UNAVAILABLE", "code")
        r = await c.post("/api/v1/signup", json=_form())
        assert (r.status_code, r.json()["code"]) == (429, "SIGNUP_TOO_FREQUENT")
        assert r.json()["details"]["retry_after"] > 0
        for _ in range(2):
            assert (await c.get("/api/v1/signup/codes/abc")).status_code == 200
        assert (await c.get("/api/v1/signup/codes/abc")).status_code == 429
    async with _public(world, "198.51.100.1") as c:
        assert (await c.post("/api/v1/signup", json=_form())).status_code == 201
    async with _public(world, "198.51.100.2") as c:
        r = await c.post("/api/v1/signup", json=_form(code="other"))
        assert (r.status_code, r.json()["code"]) == (429, "SIGNUP_DAILY_FULL")
    assert await _count(SignupCounter) > 0
    from atlas_opscenter.signup import SignupCounterSweep

    assert await SignupCounterSweep(get_sessionmaker()).tick() == 0


@pytest.mark.parametrize("created", [True, False])
async def test_no_answer_from_user_center_is_only_confirmed(
    world: World, monkeypatch: pytest.MonkeyPatch, created: bool
) -> None:
    boss = await admin_console(world.ops)
    await _open_signup(boss)
    client = world.ops.state.ops_client
    real = client.call
    lost = {"n": 0}

    async def flaky(system: str, method: str, path: str, *a: Any, **kw: Any) -> Any:
        if method == "POST" and path == "/tenants" and not lost["n"]:
            lost["n"] += 1
            if created:
                await real(system, method, path, *a, **kw)
            raise CallFailed(system, "连不上（ReadTimeout）", retryable=True)
        return await real(system, method, path, *a, **kw)

    monkeypatch.setattr(client, "call", flaky)
    async with _public(world) as c:
        r = await c.post("/api/v1/signup", json=_form())
        assert r.status_code == 201, r.text
        receipt = r.json()["receipt"]
        assert r.json()["status"] == "OPENING"
        r = await c.post("/api/v1/signup/result", json={"receipt": receipt})
        assert r.json()["status"] == "OPENING"

    async with get_sessionmaker()() as s:
        step = await s.scalar(select(OperationStep).where(OperationStep.seq == 1))
        assert step is not None and step.action == "CONFIRM_TENANT"
        assert step.next_attempt_at > datetime.now(UTC) + timedelta(minutes=2)
        await s.execute(
            update(OperationStep)
            .where(OperationStep.seq == 1)
            .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()
    await _settle(world)

    async with _public(world) as c:
        r = await c.post("/api/v1/signup/result", json={"receipt": receipt})
    codes = {t["code"] for t in (await boss.get("/api/tenants")).json()["data"]}
    if created:
        assert r.json()["status"] == "DONE"
        assert "xinghe" in codes and world.alpha.created
        assert (await _uc_login("xinghe", "zhangsan", STRONG)).status_code == 200
    else:
        assert r.json()["status"] == "VOID"
        assert "xinghe" not in codes and not world.alpha.created
        records = (await boss.get("/api/signup/records")).json()
        assert [x["status"] for x in records] == ["VOID"]


async def test_settings_need_tenant_module_levels_and_the_current_version(world: World) -> None:
    boss = await admin_console(world.ops)
    viewer = await operator(world.ops, {"OpsTenant": "READ"}, account="viewer")
    s = (await viewer.get("/api/signup/settings")).json()
    assert s["enabled"] is False and s["plan"]["valid_days"] == 30
    r = await viewer.send("PUT", "/api/signup/settings", {"enabled": True, "version": s["version"]})
    assert (r.status_code, r.json()["code"]) == (403, "MODULE_FORBIDDEN")
    r = await boss.send(
        "PUT", "/api/signup/settings", {"plan": {"blocked_apps": ["nope"]}, "version": s["version"]}
    )
    assert r.status_code == 422 and r.json()["details"]["field"] == "blocked_apps", r.text
    r = await boss.send(
        "PUT",
        "/api/signup/settings",
        {"plan": {"quotas": {"beta": {"x": 1}}}, "version": s["version"]},
    )
    assert r.status_code == 422 and r.json()["details"]["field"] == "quotas", r.text
    ok = await boss.send(
        "PUT",
        "/api/signup/settings",
        {"reserved_codes": ["VIP", "vip", "boss"], "version": s["version"]},
    )
    assert ok.json()["reserved_codes"] == ["vip", "boss"], ok.text
    r = await boss.send("PUT", "/api/signup/settings", {"enabled": True, "version": s["version"]})
    assert (r.status_code, r.json()["code"]) == (409, "VERSION_CONFLICT")
    async with get_sessionmaker()() as session:
        actions = list(
            await session.scalars(
                select(AuditEntry.action).where(AuditEntry.action == "signup.settings")
            )
        )
    assert actions == ["signup.settings"]


async def test_signup_can_leave_out_some_apps(world: World) -> None:
    boss = await admin_console(world.ops)
    made = await boss.post(
        "/api/systems/usercenter/proxy/apps", {"name": "代码仓库", "code": "coderepo"}
    )
    assert made.status_code == 201, made.text
    settings = await _open_signup(boss, plan={"apps": ["atlas"]})
    assert settings["plan"]["blocked_apps"] == [] and "apps" not in settings["plan"]

    async def signed_up(ip: str, code: str) -> dict[str, bool]:
        async with _public(world, ip) as c:
            r = await c.post("/api/v1/signup", json=_form(code))
            assert r.status_code == 201, r.text
        tenants = (await boss.get("/api/tenants")).json()["data"]
        tid = next(t["id"] for t in tenants if t["code"] == code)
        apps = (await boss.get(f"/api/systems/usercenter/proxy/tenants/{tid}/apps")).json()
        return {a["app"]["code"]: a["enabled"] for a in apps}

    got = await signed_up("203.0.113.8", "xinghe")
    assert got["atlas"] and got["coderepo"]
    r = await boss.send(
        "PUT",
        "/api/signup/settings",
        {"plan": {"blocked_apps": ["coderepo"]}, "version": settings["version"]},
    )
    assert r.status_code == 200 and r.json()["plan"]["blocked_apps"] == ["coderepo"], r.text
    got = await signed_up("203.0.113.9", "lanhai")
    assert got["atlas"] and not got["coderepo"]


def test_old_skill_switches_in_a_plan_become_atlas_skills() -> None:
    from atlas_opscenter.signup import _plan_setup

    assert _plan_setup({"install_default_skills": False}) == {"atlas": {"skills": False}}
    assert _plan_setup({"install_default_skills": True}) == {}
    old = {"setup": {"skill": {"default_skills": False}, "atlas": {"general_agent": True}}}
    assert _plan_setup(old) == {"atlas": {"general_agent": True, "skills": False}}
    both = {"setup": {"skill": {"default_skills": False}, "atlas": {"skills": True}}}
    assert _plan_setup(both) == {"atlas": {"skills": True}}
