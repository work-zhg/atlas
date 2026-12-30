from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from atlas_monitoring.business.model import Source
from atlas_monitoring.business.warehouse import Login, Unreadable, Why
from atlas_monitoring.db.base import Base
from atlas_monitoring.ops import MonitoringTenantLifecycle
from atlas_tenancy import SystemReason, TenantOwned, TenantScope, TenantViolation
from business_kit import ALL, PROVIDER, City, Company, Person, level, rule, two_months
from pydantic import SecretStr
from sqlalchemy import func, select


async def _settled(city: City, name: str, spent: float) -> tuple[Company, Person]:
    company = await city.company(name)
    two_months(city.warehouse, company.database)
    city.warehouse.use(
        company.database,
        date(2026, 12, 2),
        dept_uuid=f"d-{name}",
        dept_name=f"{name}的部门",
        cost=spent,
    )
    owner = city.person(company, f"{name}的管理员", *ALL)
    channel = await owner.channel(f"{name}的群")
    await owner.publish(name=f"{name}的规则", levels=[level(7000, channel)])
    return company, owner


async def _everything(owner: Person) -> dict[str, str]:
    (alert,) = await owner.firing()
    (found,) = (await owner("GET", "/rules"))["data"]
    (channel,) = (await owner("GET", "/channels"))["data"]
    (notice,) = (await owner("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    return {
        "alert_uuid": alert["alert_uuid"],
        "rule_uuid": found["rule_uuid"],
        "channel_uuid": channel["channel_uuid"],
        "notice_uuid": notice["notice_uuid"],
        "bot": channel["bot"]["uuid"],
    }


async def test_nobody_reaches_into_another_company(city: City) -> None:
    jia, a = await _settled(city, "企业甲", 100)
    _, b = await _settled(city, "企业乙", 900)
    await city.nine()
    theirs = await _everything(b)
    before = [await b("GET", p) for p in ("/rules", "/alerts", "/channels", "/catalog")]
    bodies: dict[tuple[str, str], Any] = {
        ("PUT", "/rules/{rule_uuid}"): {"definition": rule(levels=[level(1)]), "revision": 1},
        ("POST", "/rules/{rule_uuid}/rollback"): {"version": 1, "revision": 1},
        ("PUT", "/alerts/{alert_uuid}/silence"): {"until": "2026-12-24", "reason": "试试"},
        ("PUT", "/channels/{channel_uuid}"): {
            "name": "x",
            "kind": "bot",
            "bot_uuid": theirs["bot"],
        },
    }
    paths = (await city.http.get("/openapi.json")).json()["paths"]
    reached = [
        (method.upper(), path)
        for path, methods in paths.items()
        for method in methods
        if path.startswith("/v1") and "{" in path
    ]
    assert len(reached) >= 17
    for method, path in reached:
        real = re.sub(r"\{(\w+)\}", lambda m: theirs[m[1]], path).removeprefix("/v1")
        body = bodies.get((method, path.removeprefix("/v1")))
        if method == "GET":
            await b(method, real)
        answer = await a(method, real, body, status=404)
        missing = re.sub(r"\{(\w+)\}", lambda m: str(uuid4()), path).removeprefix("/v1")
        assert answer == {**await a(method, missing, body, status=404), **_request(answer)}
    assert [await b("GET", p) for p in ("/rules", "/alerts", "/channels", "/catalog")] == before
    for path in ("/rules", "/alerts", "/channels", "/channels/choices"):
        assert "企业乙" not in str(await a("GET", path))
    own = {n["title"] for n in city.around.told(jia)}
    assert own == {"【业务告警·警告】企业甲的规则"}
    assert {account for account, _ in city.warehouse.ran} == {"alt_1", "alt_2"}


def _request(answer: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in answer.items() if k in ("request_id",)}


async def test_writing_the_company_yourself_changes_nothing(city: City) -> None:
    _, a = await _settled(city, "企业甲", 100)
    yi, _ = await _settled(city, "企业乙", 900)
    body = {"definition": rule(group="dept", levels=[level(1)])}
    honest = await a("POST", "/rules/preview", body)
    tried = await a("POST", "/rules/preview", body, tenant_uuid=str(yi.uuid))
    assert tried == honest and "企业乙" not in str(honest)
    refused = await a(
        "POST",
        "/rules",
        {"definition": {**rule(levels=[level(1)]), "tenant_uuid": str(yi.uuid)}},
        status=422,
    )
    assert refused["code"] == "INVALID_REQUEST" or refused["message"]
    borrowed = Person(city, yi, a.uid)
    assert (await borrowed("GET", "/rules", status=404))["code"] == "UC_NOT_FOUND"
    r = await city.http.get("/v1/rules")
    assert (r.status_code, r.json()["code"]) == (401, "NOT_LOGGED_IN")


async def test_filtering_by_their_department_finds_nothing(city: City) -> None:
    _, a = await _settled(city, "企业甲", 100)
    await _settled(city, "企业乙", 900)
    only = [{"key": "d-企业乙", "name": "企业乙的部门"}]
    body = {"definition": rule(within="dept", only=only, levels=[level(1)])}
    shown = await a("POST", "/rules/preview", body)
    assert (shown["chosen"]["value"], shown["firing"]) == ("0 元", 0)
    found = await a("GET", "/options", metric="model_cost", dimension="dept", q="企业")
    assert [o["name"] for o in found["data"]] == ["企业甲的部门"]


async def test_the_database_refuses_the_wrong_account(city: City) -> None:
    jia, a = await _settled(city, "企业甲", 100)
    yi, _ = await _settled(city, "企业乙", 900)
    before = await a.firing()
    with TenantScope.enter(jia.uuid):
        async with city.world.m.sessions() as s, s.begin():
            (await s.scalar(select(Source))).database = yi.database
    await city.morning("2026-12-23")
    assert await a.firing() == before
    usage = (await city.ops("GET", "/monitoring/business/usage"))["data"]
    assert {u["name"]: u["error"] for u in usage} == {
        "企业甲": "分析库拒绝了该账号的访问",
        "企业乙": None,
    }
    login = Login("x", 1, yi.database, jia.account, SecretStr(jia.password))
    with pytest.raises(Unreadable) as refused:
        async with city.warehouse.open(login):
            pass
    assert refused.value.why is Why.DENIED


async def test_only_own_bots_and_people(city: City) -> None:
    jia, a = await _settled(city, "企业甲", 100)
    yi, b = await _settled(city, "企业乙", 900)
    theirs = yi.bot("group", "企业乙的机器人")
    body = {"name": "偷发", "kind": "bot", "bot_uuid": str(theirs)}
    assert (await a("POST", "/channels", body, status=409))["code"] == "BOT_UNAVAILABLE"
    own = jia.bot("app", "通知")
    body = {"name": "偷发", "kind": "person", "bot_uuid": str(own), "people": [b.uid]}
    assert (await a("POST", "/channels", body, status=422))["code"] == "CHANNEL_INVALID"
    names = {x["name"] for x in (await a("GET", "/bots", kind="bot"))["data"]}
    assert names == {"企业甲的群"}
    assert (await a("GET", "/people", q="企业乙"))["data"] == []
    (channel,) = (await b("GET", "/channels"))["data"]
    given = rule(name="发给别家", levels=[level(1, channel["channel_uuid"])])
    refused = await a("POST", "/rules", {"definition": given, "publish": True}, status=422)
    assert refused["details"]["problems"][0]["field"] == "levels.0.channels"


async def test_same_names_do_not_collide(city: City) -> None:
    _, a = await _settled(city, "企业甲", 100)
    _, b = await _settled(city, "企业乙", 900)
    for one in (a, b):
        await one("POST", "/rules", {"definition": rule(name="同名", levels=[level(1)])})
    again = {"definition": rule(name="同名", levels=[level(1)])}
    assert (await a("POST", "/rules", again, status=409))["code"] == "NAME_TAKEN"


async def test_one_company_using_a_lot_only_affects_itself(city: City) -> None:
    city.world.m.settings.biz_max_rules = 3
    _, a = await _settled(city, "企业甲", 100)
    _, b = await _settled(city, "企业乙", 900)
    for i in range(2):
        await a("POST", "/rules", {"definition": rule(name=f"第 {i}", levels=[level(1)])})
    more = {"definition": rule(name="再来", levels=[level(1)])}
    refused = await a("POST", "/rules", more, status=409)
    assert (refused["code"], refused["message"]) == ("RULES_FULL", "规则已达上限 3 条")
    (first, *_) = (await a("GET", "/rules"))["data"]
    await a("POST", f"/rules/{first['rule_uuid']}/copy", status=409)
    await b("POST", "/rules", more)


async def test_one_broken_company_does_not_hold_back_the_rest(city: City) -> None:
    jia, _ = await _settled(city, "企业甲", 100)
    _, b = await _settled(city, "企业乙", 900)
    city.warehouse.accounts.pop(jia.account)
    await city.morning("2026-12-23")
    (alert,) = await b.firing()
    assert alert["value"] == "9,197.57 元"


async def test_every_table_is_owned_and_closing_removes_all(city: City) -> None:
    jia, a = await _settled(city, "企业甲", 100)
    _, b = await _settled(city, "企业乙", 900)
    await city.nine()
    owned = [m.class_ for m in Base.registry.mappers if issubclass(m.class_, TenantOwned)]
    assert {x.__tablename__ for x in owned} == {
        name
        for name in Base.metadata.tables
        if name.startswith("mon_biz_") and name != "mon_biz_catalog"
    }
    with pytest.raises(TenantViolation):
        async with city.world.m.sessions() as s:
            await s.scalar(select(Source))

    async def rows() -> dict[str, tuple[int, int]]:
        found = {}
        with TenantScope.system(SystemReason.SWEEP):
            async with city.world.m.sessions() as s:
                for model in owned:
                    stmt = select(func.count()).select_from(model)
                    mine = await s.scalar(stmt.where(model.tenant_uuid == jia.uuid))
                    found[model.__tablename__] = (mine or 0, (await s.scalar(stmt) or 0))
        return found

    assert all(mine >= 1 and total > mine for mine, total in (await rows()).values())
    before = await b("GET", "/rules")
    await city.provide("DELETE", f"/tenants/{jia.uuid}/alert-sources/{PROVIDER}")
    refused = await a("GET", "/rules", status=409)
    assert refused["code"] == "BUSINESS_NOT_READY"
    report = await city.ops("DELETE", f"/tenants/{jia.uuid}")
    assert report["remaining"] is False
    left = await rows()
    assert all(mine == 0 and total >= 1 for mine, total in left.values())
    assert await b("GET", "/rules") == before
    assert {*MonitoringTenantLifecycle.purge_order} == {*owned}


async def test_only_the_provider_may_register(city: City) -> None:
    company, _ = await _settled(city, "企业甲", 100)
    path = f"/tenants/{company.uuid}/alert-sources/{PROVIDER}"
    await city.provide("DELETE", path, key="demo_wrong_key", status=401)
    unknown = f"/tenants/{company.uuid}/alert-sources/someone"
    assert (await city.provide("DELETE", unknown, status=403))["code"] == "UNKNOWN_PROVIDER"
    city.warehouse.accounts[company.account] = (company.database, "demo_changed")
    body = {"host": "h", "port": 1, "database": company.database, "account": company.account}
    refused = await city.provide("PUT", path, {**body, "password": "demo_wrong"}, status=503)
    assert refused["code"] == "SOURCE_TEST_FAILED"
    await city.register(company, password="demo_changed")
    await city.register(company, password="demo_changed")
