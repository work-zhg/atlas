from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable, Iterator
from datetime import datetime
from typing import Any

import pytest
from atlas_dataviews import Asker
from atlas_dataviews.journal import CHECKS_FAILED
from atlas_dataviews.rewrite import SqlTree, TenantFilter
from atlas_monitoring.alerts import Alert
from atlas_monitoring.api.app import create_app
from atlas_monitoring.notify import Channel
from atlas_monitoring.rules import Rule, RuleVersion
from atlas_tenancy import SystemReason, TenantScope
from kit import ALL_VIEWS, BY_DEPT, BY_TENANT, City, Person, rule, when
from sqlalchemy import select
from view_escapes import ESCAPES, NESTED, PLATFORM_ONLY, REFUSED, Escape
from view_lake import CLOUD, NORTH, PLATFORM, TENANT_DAY, USAGE


async def _run(who: Person, escapes: Iterable[Escape]) -> AsyncIterator[tuple[Escape, Any]]:
    for escape in escapes:
        body = {"engine": "sql", "query": escape.sql}
        yield escape, await _call(who, "POST", "/rules/run", {"body": body})


async def test_no_way_of_writing_sees_another_company(city: City) -> None:
    others = {str(CLOUD), str(PLATFORM), "产品部", "平台组"}
    ran = 0
    async for escape, r in _run(city.lin(), ESCAPES + NESTED):
        assert r.status_code == 200, (escape.name, r.text)
        seen = {v for row in r.json()["rows"] for v in row.values() if v}
        assert not seen & others, escape.name
        ran += bool(seen)
    assert ran >= len(ESCAPES + NESTED) - 5


async def test_everything_else_is_refused(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    async for escape, r in _run(lin, REFUSED + PLATFORM_ONLY):
        said = (r.status_code, r.json()["code"])
        assert said in ((400, "VIEW_SQL_REFUSED"), (422, "VALIDATION_FAILED")), escape.name
        d = {**rule(when("cost > 1", group)), "query": escape.sql}
        body = {"engine": "sql", "publish": True, "definition": d}
        saved = await _call(lin, "POST", "/rules", {"body": body})
        assert saved.status_code in (400, 422), escape.name
    assert city.lake.sent == []
    assert (await lin("GET", "/rules"))["total"] == 0


async def test_only_the_platform_reads_platform_views(city: City) -> None:
    chen = city.chen()
    ran = await chen("POST", "/rules/run", {"engine": "sql", "query": BY_TENANT})
    assert {r["tenant_name"] for r in ran["rows"]} == {"北辰制造", "云岭科技", "平台企业"}
    assert ran["executed"] is None
    mine = await chen("POST", "/rules/run", {"engine": "sql", "query": BY_DEPT})
    assert [r["dept_name"] for r in mine["rows"]] == ["平台组"]

    zhao = city.lin("赵衡", views=(*ALL_VIEWS, TENANT_DAY))
    names = {v["name"] for v in (await zhao("GET", "/views"))["data"]}
    assert names == {*ALL_VIEWS}
    await zhao("GET", f"/views/{TENANT_DAY}", status=404)
    await zhao("GET", f"/views/{TENANT_DAY}/rows", status=404)
    await zhao("POST", "/rules/run", {"engine": "promql", "query": "up"}, status=403)
    await zhao("GET", "/metrics", status=403)
    chief = city.person(NORTH, "冒充的", "platform_alert:manage", views=(TENANT_DAY,))
    me = await chief("GET", "/me")
    assert (me["platform"], me["configures"]) == (False, False)


async def test_no_view_permission_hides_the_rule(city: City) -> None:
    lin, zhou = city.lin(), city.lin("周也", views=())
    rule_uuid = await lin.save(rule(when("cost > 50", await lin.channel())))
    (alert,) = await lin.firing()
    assert await zhou.firing() == []
    assert (await zhou("GET", "/rules"))["total"] == 0
    await zhou("GET", f"/rules/{rule_uuid}", status=404)
    await zhou("GET", f"/alerts/{alert['alert_uuid']}", status=404)
    seen = await zhou("GET", f"/views/{USAGE}")
    assert (seen["readable"], seen["owners"], seen["level"]) == (False, ["企业管理员"], "NONE")
    assert (await lin("GET", f"/views/{USAGE}"))["level"] == "READ"
    assert "cost" in {c["name"] for c in seen["columns"]}
    denied = await zhou("GET", f"/views/{USAGE}/rows", status=403)
    assert denied["code"] == "VIEW_DENIED"
    refused = await zhou("POST", "/rules/run", {"engine": "sql", "query": BY_DEPT}, status=403)
    assert refused["code"] == "VIEW_DENIED"

    lin.company.grants[lin.uid] = {}
    await lin("GET", f"/rules/{rule_uuid}", status=404)
    city.spend({"财务部": 80})
    city.updated("2026-12-30T14:32")
    await city.tick()
    zhou.company.grants[zhou.uid] = {USAGE: "READ"}
    assert [a["object"] for a in await zhou.firing()] == ["财务部"]


async def test_preview_is_locked_to_the_company(city: City) -> None:
    lin, chen = city.lin(), city.chen()
    rows = await lin("GET", f"/views/{USAGE}/rows", day="2026-12-30")
    at = rows["columns"].index("dept_name")
    assert {r[at] for r in rows["data"]} == {"研发部", "财务部"}
    await lin("GET", f"/views/{USAGE}/rows", company=str(CLOUD), status=400)
    companies = (await chen("GET", f"/views/{TENANT_DAY}/companies"))["data"]
    assert {c["name"] for c in companies} == {"北辰制造", "云岭科技", "平台企业"}
    one = await chen("GET", f"/views/{TENANT_DAY}/rows", company=str(CLOUD))
    name = one["columns"].index("tenant_name")
    assert {r[name] for r in one["data"]} == {"云岭科技"}


async def test_no_role_no_entry(city: City) -> None:
    nobody = city.person(NORTH, "孟二", views=ALL_VIEWS)
    assert (await nobody("GET", "/me"))["configures"] is False
    routes = [*_routes(city)]
    assert len(routes) > 40
    for method, path in routes:
        if path != "/me":
            r = await _call(nobody, method, path, {})
            assert r.status_code == 403, (method, path, r.text)
    assert (await city.http.get("/v1/rules")).status_code == 401


def _routes(city: City) -> Iterator[tuple[str, str]]:
    app = create_app(settings=city.m.settings, monitoring=city.m)
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/v1/"):
            for method in methods:
                yield method.upper(), path.removeprefix("/v1")


BODIES: dict[str, Any] = {
    "PUT /rules/{rule_uuid}": lambda x: {
        "engine": "sql",
        "definition": rule(when("cost > 1", x["channel_uuid"])),
        "revision": x["revision"],
    },
    "POST /rules/{rule_uuid}/rollback": lambda x: {"version": 1, "revision": x["revision"]},
    "POST /rules/{rule_uuid}/restore": lambda x: {"revision": x["revision"]},
    "PUT /alerts/{alert_uuid}/silence": lambda x: {"until": "2026-12-31"},
    "PUT /channels/{channel_uuid}": lambda x: {
        "name": "改名",
        "kind": "bot",
        "bot_uuid": x["own_bot"],
    },
    "POST /rules/judge": lambda x: {
        "engine": "sql",
        "definition": rule(when("cost > 1", x["channel_uuid"])),
        "columns": [],
        "rows": [],
        "rule_uuid": x["rule_uuid"],
    },
}
WITHOUT_AN_ID = {
    "GET /me",
    "GET /views",
    "GET /views/{name}",
    "GET /views/{name}/rows",
    "GET /views/{name}/companies",
    "GET /metrics",
    "GET /rules",
    "POST /rules",
    "POST /rules/run",
    "GET /alerts",
    "GET /channels",
    "POST /channels",
    "GET /channels/choices",
    "GET /bots",
    "GET /people",
    "GET /outlines/search",
    "GET /outlines/views",
    "GET /outlines/rule",
    "POST /outlines/trial",
    "POST /outlines/rules",
    "PATCH /outlines/rule",
    "POST /outlines/rule/publish",
    "POST /outlines/rule/switch",
}


async def _call(who: Person, method: str, path: str, ids: dict[str, Any]) -> Any:
    key = f"{method} {path}"
    body = ids.get("body") or (BODIES[key](ids) if ids and key in BODIES else None)
    full = re.sub(r"\{(\w+)\}", lambda m: str(ids.get(m[1], NORTH)), path)
    return await who.city.http.request(
        method,
        f"/v1{full}",
        json=body,
        headers={"X-Tenant-Id": str(who.company.uuid), "X-Uid": who.uid},
    )


async def test_ids_of_another_company_do_nothing(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    rule_uuid = await lin.save(rule(when("cost > 50", group)))
    await city.notify()
    (alert,) = await lin.firing()
    (notice,) = (await lin("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    han = city.person(CLOUD, "韩一", "alert:manage", views=ALL_VIEWS)
    ids = {
        "rule_uuid": rule_uuid,
        "alert_uuid": alert["alert_uuid"],
        "notice_uuid": notice["notice_uuid"],
        "channel_uuid": group,
        "revision": (await lin.rule(rule_uuid))["revision"],
        "own_bot": han.company.bot("group", "云岭的群"),
    }
    before = await _everything(city)
    tried = set()
    for method, path in _routes(city):
        key = f"{method} {path}"
        if key in WITHOUT_AN_ID:
            continue
        tried.add(key)
        r = await _call(han, method, path, ids)
        assert r.status_code == 404, (key, r.status_code, r.text)
    assert len(tried) == 19
    assert await _everything(city) == before
    stolen = {"engine": "sql", "definition": rule(when("cost > 1", group)), "publish": True}
    refused = await han("POST", "/rules", stolen, status=422)
    assert refused["details"]["problems"][0]["message"] == "请为每个条件选择通知对象"
    await han("POST", "/channels", {**_bot(notice), "bot_uuid": ids["own_bot"]}, status=201)
    borrowed = {**_bot(notice), "name": "借来的", "bot_uuid": next(iter(lin.company.bots))}
    await han("POST", "/channels", borrowed, status=409)


def _bot(notice: dict[str, Any]) -> dict[str, Any]:
    return {"name": notice["channel"], "kind": "bot"}


async def _everything(city: City) -> dict[str, Any]:
    out = {}
    with TenantScope.system(SystemReason.SWEEP):
        async with city.m.sessions() as s:
            # 逐个：几张表，每张查一次
            for model in (Rule, RuleVersion, Alert, Channel):
                rows = await s.execute(select(model.__table__))
                out[model.__tablename__] = [tuple(map(str, r)) for r in rows]
    return out


async def test_broken_rewrite_is_caught(city: City, monkeypatch: pytest.MonkeyPatch) -> None:
    lin = city.lin()
    whole = TenantFilter.apply

    def broken(tree: SqlTree, asker: Asker, until: datetime) -> str:
        return whole(tree, asker, until).replace(str(asker.tenant_uuid), str(CLOUD))

    monkeypatch.setattr(TenantFilter, "apply", staticmethod(broken))
    before = _checks_failed()
    query = {"engine": "sql", "query": BY_DEPT}
    assert (await lin("POST", "/rules/run", query, status=500))["code"] == "VIEW_CHECK_FAILED"
    assert city.lake.sent == []
    assert _checks_failed() == before + 1


def _checks_failed() -> float:
    (metric,) = CHECKS_FAILED.collect()
    return metric.samples[0].value
