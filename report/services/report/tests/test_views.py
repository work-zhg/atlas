from __future__ import annotations

from typing import Any

import pytest
from atlas_dataviews import ViewsUnreadable, Why
from conftest import Env
from fakes import OTHER_TENANT, Person
from view_escapes import ESCAPES, NESTED, PLATFORM_ONLY, REFUSED, Escape
from view_lake import CALLS, CLOUD, NAMES, NORTH, TENANT_DAY, USAGE

BY_DEPT = f"SELECT biz_date, dept_name, model, SUM(cost) AS cost FROM {USAGE} GROUP BY 1, 2, 3"
COST = {"name": "模型费用", "expr": "SUM(cost)", "unit": "元"}
NOW = "2026-12-30T14:30"


@pytest.fixture
def lin(env: Env) -> Person:
    env.clock.at(NOW)
    views = {USAGE: "OWNER", CALLS: "OWNER"}
    return env.uc.add("林溪", "linxi", manager=True, views=views)


def draft(sql: str = BY_DEPT, **over: Any) -> dict[str, Any]:
    return {
        "name": "部门费用",
        "visibility": "public",
        "origin": "view",
        "query": sql,
        "fields": [],
        "metrics": [COST],
        **over,
    }


async def make(env: Env, who: Person, sql: str = BY_DEPT, **over: Any) -> dict[str, Any]:
    return await env.call(who, "POST", "/datasets", draft(sql, **over), status=201)


async def run(env: Env, who: Person, sql: str, *, status: int = 200) -> Any:
    body = {"origin": "view", "query": sql}
    return await env.call(who, "POST", "/datasets/run", body, status=status)


async def test_a_query_over_a_view_sees_only_this_company(env: Env, lin: Person) -> None:
    out = await run(env, lin, f"SELECT dept_name, SUM(cost) AS cost FROM {USAGE} GROUP BY 1")
    assert {r[0] for r in out["rows"]} == {"研发部", "财务部"}
    assert [(c["name"], c["title"], c["unit"]) for c in out["columns"]] == [
        ("dept_name", "部门", ""),
        ("cost", "费用", "元"),
    ]
    assert f"tenant_uuid = '{NORTH}'" in out["sent"].replace("`", "")
    assert out["data_until"] == "2026-12-30T14:27:00+08:00"


async def test_a_dataset_takes_names_and_units_from_the_view(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    assert (ds["origin"], ds["conn_uuid"], ds["source_names"]) == ("view", None, ["模型用量日汇总"])
    assert [(f["code"], f["label"]) for f in ds["fields"]] == [
        ("biz_date", "业务日期"),
        ("dept_name", "部门"),
        ("model", "模型"),
        ("cost", "费用"),
    ]
    assert (ds["time_field"], ds["time_grain"]) == ("biz_date", "day")
    (m,) = ds["metrics"]
    assert (m["name"], m["unit"], m["error"]) == ("模型费用", "元", None)


async def test_a_chart_reads_through_the_dataset_not_the_view(env: Env, lin: Person) -> None:
    ds = await make(env, lin, visibility="private")
    out = await env.ask(env.wang, ds, "模型费用", dims=[{"field": "dept_name"}])
    assert out["failure"]["code"] == "NO_PERMISSION"
    assert out["failure"]["message"] == "没有数据权限，请联系 林溪 授权"
    env.uc.grant(env.wang, ds["dataset_uuid"])
    got = (await env.ask(env.wang, ds, "模型费用", dims=[{"field": "dept_name"}]))["result"]
    assert dict(got["rows"]) == {"研发部": 90 * 40, "财务部": 10 * 40}
    assert (got["columns"][1]["unit"], got["data_until"]) == ("元", "2026-12-30T14:27:00+08:00")
    assert (got["late"], got["unpriced"]) == (False, False)
    again = await env.ask(lin, ds, "模型费用", dims=[{"field": "dept_name"}])
    assert again["result"]["cached"] is True


async def test_every_query_goes_through_the_checks(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    env.lake.sent.clear()
    await env.ask(lin, ds, "模型费用", dims=[{"field": "dept_name"}], refresh=True)
    where = [{"field": "dept_name", "op": "in", "values": ["研发部", "x' OR '1'='1"]}]
    got = await env.ask(lin, ds, "模型费用", filters=where)
    assert got["result"]["rows"] == [[90 * 40]]
    body = {"dataset": ds["dataset_uuid"], "field": "dept_name"}
    assert (await env.call(lin, "POST", "/query/values", body))["values"] == ["研发部", "财务部"]
    assert (await env.call(lin, "GET", f"/datasets/{ds['dataset_uuid']}/rows"))["ok"]
    assert env.lake.sent and all(str(NORTH) in x and str(CLOUD) not in x for x in env.lake.sent)


async def _seen(env: Env, who: Person, sql: str) -> list[str]:
    cells: list[Any] = []
    out = await run(env, who, sql)
    cells += [v for row in out["rows"] for v in row]
    return [str(v) for v in cells]


@pytest.mark.parametrize("escape", ESCAPES, ids=lambda e: e.name)
async def test_no_way_out_of_the_company(env: Env, lin: Person, escape: Escape) -> None:
    seen = await _seen(env, lin, escape.sql)
    assert not {str(CLOUD), "产品部", "韩一"} & {*seen}
    cost = {"name": "行数", "expr": "COUNT(*)"}
    r = await env.http.post(
        "/v1/datasets", json=draft(escape.sql, metrics=[cost]), headers=env.as_(lin)
    )
    if r.status_code != 201:
        assert r.json()["code"] in ("DUPLICATE_LABEL", "DUPLICATE_COLUMN"), r.text
        return
    ds = r.json()
    dims = [{"field": f["code"]} for f in ds["fields"] if f["kind"] == "dimension"][:1]
    out = await env.ask(env.wang, ds, "行数", dims=dims)
    assert out["ok"], out
    assert not {str(CLOUD), "产品部", "韩一"} & {str(v) for r in out["result"]["rows"] for v in r}


async def test_no_way_out_when_nested(env: Env, lin: Person) -> None:
    for escape in NESTED:
        seen = await _seen(env, lin, escape.sql)
        assert not {str(CLOUD), "产品部"} & {*seen}, escape.name


@pytest.mark.parametrize("escape", REFUSED, ids=lambda e: e.name)
async def test_what_is_refused_never_reaches_the_lake(
    env: Env, lin: Person, escape: Escape
) -> None:
    for path, body in (
        ("/datasets/run", {"origin": "view", "query": escape.sql}),
        ("/datasets", draft(escape.sql, metrics=[{"name": "行数", "expr": "COUNT(*)"}])),
    ):
        r = await env.http.post(f"/v1{path}", json=body, headers=env.as_(lin))
        assert 400 <= r.status_code < 500, (escape.name, r.status_code, r.text)
    assert env.lake.sent == []


@pytest.mark.parametrize("escape", PLATFORM_ONLY, ids=lambda e: e.name)
async def test_platform_views_do_not_exist_for_others(
    env: Env, lin: Person, chen: Person, escape: Escape
) -> None:
    out = await run(env, lin, escape.sql, status=400)
    assert out["code"] == "VIEW_SQL_REFUSED" and "各企业用量" not in out["message"]
    assert env.lake.sent == []
    await run(env, chen, escape.sql)


async def test_editing_needs_the_view_viewing_needs_the_dataset(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    out = await run(env, env.lina, BY_DEPT, status=403)
    assert (out["code"], "模型用量日汇总" in out["message"]) == ("VIEW_DENIED", True)
    seen = await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}")
    said = "没有「模型用量日汇总」的数据权限，请联系 林溪 授权"
    assert (seen["readable"], seen["locked"]) == (True, said)
    body = draft(version=ds["version"], name="改名")
    out = await env.call(env.lina, "PUT", f"/datasets/{ds['dataset_uuid']}", body, status=403)
    assert (out["code"], out["message"]) == ("VIEW_DENIED", said)
    assert (await env.ask(env.lina, ds, "模型费用"))["ok"]
    await env.call(env.lina, "DELETE", f"/datasets/{ds['dataset_uuid']}", status=204)


async def test_platform_datasets_cover_every_company(env: Env, chen: Person) -> None:
    env.clock.at(NOW)
    sql = f"SELECT biz_date, tenant_name, cost FROM {TENANT_DAY}"
    ds = await make(env, chen, sql, name="各企业用量")
    plain = env.uc.add("苏禾", "suhe", tenant=chen.tenant)
    got = await env.ask(plain, ds, "模型费用", dims=[{"field": "tenant_name"}])
    assert {r[0] for r in got["result"]["rows"]} == {*NAMES.values()}
    helper = env.uc.add("赵一", "zhao", tenant=chen.tenant, manager=True, views=dict(chen.views))
    seen = await env.call(helper, "GET", f"/datasets/{ds['dataset_uuid']}")
    assert seen["locked"] == "没有「平台报表配置」角色"


async def test_today_ends_where_the_data_ends(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    board = await env.call(lin, "POST", "/dashboards", {"name": "费用"}, status=201)
    url = f"/dashboards/{board['dashboard_uuid']}"
    query = {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "模型费用")]}
    doc = {
        "name": "费用",
        "charts": [{"title": "今天", "query": query, "view": {"type": "Kpi"}}],
        "filters": [{"kind": "time", "title": "时间", "props": {"grain": "day", "default": "td"}}],
        "version": board["version"],
    }
    board = await env.call(lin, "PUT", url, doc)
    asked = {
        "dashboard": board["dashboard_uuid"],
        "chart": board["charts"][0]["chart_uuid"],
        "filters": {board["filters"][0]["filter_uuid"]: "td"},
    }
    env.clock.at("2026-12-31T00:20")
    got = (await env.call(lin, "POST", "/query", asked))["result"]
    assert (got["rows"], got["late"]) == ([[100]], True)


async def test_views_that_change_every_minute_are_cached_for_a_minute(
    env: Env, lin: Person
) -> None:
    ds = await make(env, lin)
    env.lake.sent.clear()
    await env.ask(lin, ds, "模型费用")
    raw = env.rp.redis.raw
    kept = [k async for k in raw.scan_iter(match=f"*{ds['dataset_uuid']}*")]
    assert kept and all([0 < await raw.pttl(k) <= 60_000 for k in kept])


async def test_models_without_a_price_are_said(env: Env, lin: Person) -> None:
    env.lake.unpriced(NORTH, "deepseek-v4")
    ds = await make(env, lin)
    got = await env.ask(env.wang, ds, "模型费用")
    assert got["result"]["unpriced"] is True
    calls = f"SELECT biz_date, call_count FROM {USAGE}"
    other = await make(env, lin, calls, name="次数", metrics=[{"name": "次数", "expr": "COUNT(*)"}])
    assert (await env.ask(env.wang, other, "次数"))["result"]["unpriced"] is False


async def test_the_lake_being_down_is_not_an_empty_chart(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    env.lake.fails = ViewsUnreadable(Why.UNREACHABLE)
    out = await env.ask(env.wang, ds, "模型费用")
    assert out["failure"]["code"] == "UNREACHABLE", out
    listed = await env.call(env.wang, "GET", "/datasets")
    assert listed["total"] == 1


async def test_views_can_be_listed_and_previewed_here_too(env: Env, lin: Person) -> None:
    rows = await env.call(lin, "GET", "/views")
    assert {v["name"] for v in rows["data"]} == {USAGE, CALLS}
    await env.call(env.wang, "GET", "/views", status=403)
    out = await env.call(lin, "GET", f"/views/{USAGE}/rows")
    assert out["data"]


async def test_metrics_are_for_the_platform_company(env: Env, lin: Person, chen: Person) -> None:
    env.metrics.lines = [({"node": "n1"}, lambda _: 0.5), ({"node": "n2"}, lambda _: 0.7)]
    body = {
        "name": "磁盘",
        "visibility": "public",
        "origin": "metrics",
        "metrics": [{"name": "磁盘使用率", "expr": "disk_usage", "unit": "%"}],
    }
    out = await env.call(lin, "POST", "/datasets", body, status=403)
    assert out["code"] == "PLATFORM_ONLY"
    await env.call(lin, "GET", "/metrics", status=403)
    assert (await env.call(chen, "GET", "/metrics", q="load"))["data"][0]["name"] == "node_load1"

    run = {"origin": "metrics", "query": "disk_usage"}
    out = await env.call(chen, "POST", "/datasets/run", run)
    assert (out["rows"], [c["name"] for c in out["columns"]]) == (
        [["n1", 0.5], ["n2", 0.7]],
        ["node", "value"],
    )
    ds = await env.call(chen, "POST", "/datasets", body, status=201)
    assert (ds["promql"], ds["source_names"], ds["time_grain"]) == (True, [], "minute")
    (m,) = ds["metrics"]
    assert (m["unit"], m["rollup"], m["data_type"]) == ("%", "max", "decimal")
    plain = env.uc.add("苏禾", "suhe", tenant=chen.tenant)
    got = await env.call(plain, "GET", f"/datasets/{ds['dataset_uuid']}/rows")
    assert [(x["object"], x["value"], x["unit"]) for x in got["current"]] == [
        ("n1", 0.5, "%"),
        ("n2", 0.7, "%"),
    ]


async def test_another_companys_things_do_not_exist(env: Env, lin: Person) -> None:
    ds = await make(env, lin)
    conn = await env.add_dw()
    board = await env.call(lin, "POST", "/dashboards", {"name": "费用"}, status=201)
    chart = {
        "title": "费用",
        "query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "模型费用")]},
        "view": {"type": "Kpi"},
    }
    doc = {
        "name": "费用",
        "charts": [chart],
        "filters": [{"kind": "dimension", "title": "部门", "field_code": "dept_name"}],
        "version": board["version"],
    }
    url = f"/dashboards/{board['dashboard_uuid']}"
    board = await env.call(lin, "PUT", url, doc)
    await env.call(lin, "POST", f"{url}/publish", {"published": True, "version": board["version"]})
    boss = env.uc.add("韩一", "han", tenant=OTHER_TENANT, manager=True, platform=True)
    boss.views = {USAGE: "OWNER", CALLS: "OWNER"}
    boss.all_datasets = True

    theirs = {
        "dataset_uuid": ds["dataset_uuid"],
        "conn_uuid": conn["conn_uuid"],
        "dashboard_uuid": board["dashboard_uuid"],
        "chart_uuid": board["charts"][0]["chart_uuid"],
        "table": "dws_sales_m",
        "name": USAGE,
    }
    bodies = {
        "/v1/datasets/{dataset_uuid}": draft(version=1),
        "/v1/connections/{conn_uuid}": _connection(version=1),
        "/v1/connections/{conn_uuid}/test": None,
        "/v1/dashboards/{dashboard_uuid}": {**doc, "charts": []},
        "/v1/dashboards/{dashboard_uuid}/publish": {"published": False, "version": 1},
        "/v1/dashboards/{dashboard_uuid}/star": {"on": True},
        "/v1/dashboards/{dashboard_uuid}/copy": {},
        "/v1/dashboards/{dashboard_uuid}/export": {"filters": {}},
        "/v1/dashboards/{dashboard_uuid}/charts": {**chart, "version": 1},
        "/v1/dashboards/{dashboard_uuid}/charts/{chart_uuid}": {**chart, "version": 1},
        "/v1/dashboards/{dashboard_uuid}/charts/{chart_uuid}/copy-to": {
            "target": board["dashboard_uuid"],
            "version": 1,
        },
    }
    tried = 0
    for path, item in env.app.openapi()["paths"].items():
        if "{" not in path or path.startswith(("/ops", "/v1/views")):
            continue
        for method in item:
            body = bodies.get(path) if method in ("put", "post", "patch") else None
            r = await env.http.request(
                method,
                path.format(**theirs),
                json=body,
                params={"version": 1} if method == "delete" else {},
                headers=env.as_(boss),
            )
            if path.endswith("/rows"):
                assert r.json()["failure"]["code"] == "DATASET_DELETED", r.text
            else:
                assert r.status_code == 404, (method, path, r.status_code, r.text)
            tried += 1
    assert tried >= 15
    ask = {"dashboard": theirs["dashboard_uuid"], "chart": theirs["chart_uuid"]}
    await env.call(boss, "POST", "/query", ask, status=404)
    out = await env.call(boss, "POST", "/query", {"query": chart["query"]})
    assert out["failure"]["code"] == "DATASET_DELETED"
    assert (await env.call(boss, "GET", "/datasets"))["total"] == 0


def _connection(**over: Any) -> dict[str, Any]:
    return {
        "name": "x",
        "kind": "postgresql",
        "host": "dw.test",
        "database": "x",
        "account": "a",
        "password": "demo_pass",
        **over,
    }


async def test_each_query_over_a_view_is_logged(
    env: Env, lin: Person, caplog: pytest.LogCaptureFixture
) -> None:
    ds = await make(env, lin)
    caplog.clear()
    with caplog.at_level("INFO"):
        await env.ask(env.wang, ds, "模型费用")
    said: list[Any] = [r for r in caplog.records if r.getMessage() == "查了数据视图"]
    assert (said[0].tenant, said[0].uid, said[0].views) == (str(NORTH), env.wang.uid, USAGE)
