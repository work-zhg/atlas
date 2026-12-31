from __future__ import annotations

from typing import Any

import pytest
from conftest import Env, sql_of
from fake_dw import FakeWarehouse
from fakes import Person


async def _dw(env: Env) -> str:
    return (await env.add_dw())["conn_uuid"]


async def test_running_a_query_shows_what_comes_back(env: Env) -> None:
    conn = await _dw(env)
    body = {"origin": "own", "conn_uuid": conn, "query": sql_of("dws_sales_m") + ";"}
    out = await env.call(env.lina, "POST", "/datasets/run", body)
    assert (len(out["rows"]), out["more"], out["sent"]) == (92, False, None)
    assert [(c["name"], c["type"]) for c in out["columns"]][:4] == [
        ("stat_month", "date"),
        ("region", "text"),
        ("channel", "text"),
        ("order_cnt", "number"),
    ]
    twice = f"{sql_of('dws_sales_m')} UNION ALL {sql_of('dws_sales_m')}"
    out = await env.call(env.lina, "POST", "/datasets/run", {**body, "query": twice})
    assert (len(out["rows"]), out["more"]) == (100, True)


@pytest.mark.parametrize(
    ("sql", "said"),
    [
        ("", "请填写 SQL"),
        ("  -- 只有注释", "请填写 SQL"),
        ("SELECT 1; SELECT 2", "只能写一条 SQL"),
        ("DELETE FROM dws_sales_m", "只能写 SELECT 查询"),
        ("WITH x AS (DELETE FROM dws_sales_m RETURNING *) SELECT * FROM x", "只能写 SELECT 查询"),
        ("SELECT * INTO copied FROM dws_sales_m", "只能写 SELECT 查询"),
        ("SELECT * FROM dws_sales_m FOR UPDATE", "只能写 SELECT 查询"),
        ("SELECT * FROM dws_sales_m WHERE amount > $1", "不支持参数"),
        ("SELECT 'a FROM dws_sales_m", "引号或注释没有写完"),
        ("SELECT * FROM dws_sales_m) AS x, (SELECT 1", "语法错误"),
        ("SELECT nope FROM dws_sales_m", "字段不存在"),
        ("SELECT * FROM nope", "数据表不存在"),
    ],
)
async def test_what_cannot_run_says_why(env: Env, dw: FakeWarehouse, sql: str, said: str) -> None:
    body = {"origin": "own", "conn_uuid": await _dw(env), "query": sql}
    out = await env.call(env.lina, "POST", "/datasets/run", body, status=422)
    assert (out["code"], said in out["message"]) == ("SQL_REFUSED", True), out
    assert dw.sent == [] or "nope" in sql


async def test_metrics_are_measured_while_editing(env: Env) -> None:
    conn = await _dw(env)
    body = {
        "origin": "own",
        "conn_uuid": conn,
        "query": sql_of("dws_sales_m"),
        "columns": [
            {"name": "region", "type": "text"},
            {"name": "amount", "type": "number"},
            {"name": "gross_profit", "type": "number"},
        ],
        "metrics": [
            {"name": "毛利率", "expr": "SUM(gross_profit) / SUM(amount)"},
            {"name": "写错的", "expr": "SUM(region)"},
            {"name": "大区数", "expr": "COUNT(DISTINCT region)"},
            {"name": "没写完", "expr": "SUM(amount"},
        ],
    }
    margin, wrong, regions, open_ = await env.call(env.lina, "POST", "/datasets/measure", body)
    assert margin["value"] == pytest.approx(0.3)
    assert (margin["data_type"], margin["error"]) == ("percent", None)
    assert "不是数值" in wrong["error"] and wrong["value"] is None
    assert (regions["value"], regions["data_type"]) == (2, "integer")
    assert "缺少右括号" in open_["error"] and open_["pos"] > 0


async def test_one_bad_metric_does_not_hide_the_others(env: Env) -> None:
    body = {
        "origin": "own",
        "conn_uuid": await _dw(env),
        "query": "SELECT region, amount FROM dws_sales_m",
        "columns": [{"name": n, "type": "number"} for n in ("amount", "gone")],
        "metrics": [{"name": n, "expr": f"SUM({n})"} for n in ("amount", "gone")],
    }
    good, bad = await env.call(env.lina, "POST", "/datasets/measure", body)
    assert good["value"] > 0 and good["error"] is None
    assert "gone" in bad["error"]


async def test_saving_keeps_the_query_and_registers_private_ones(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), name="销售月汇总")
    fields = {f["code"]: f for f in ds["fields"]}
    assert (fields["amount"]["label"], fields["amount"]["kind"]) == ("销售额", "number")
    assert fields["region"]["kind"] == "dimension"
    assert (ds["time_field"], ds["time_grain"]) == ("stat_month", "month")
    metrics = {m["name"]: m for m in ds["metrics"]}
    assert metrics["销售额"]["expr"] == "SUM(amount)"
    assert (metrics["订单数"]["data_type"], metrics["销售额"]["data_type"]) == (
        "integer",
        "decimal",
    )
    assert (ds["visibility"], ds["readable"], ds["owned"]) == ("private", True, True)
    assert (ds["locked"], ds["removable"], ds["owner_name"]) == (None, True, "李娜")
    assert ds["query"] == sql_of("dws_sales_m") and ds["source_names"] == ["经营数据源"]
    assert env.uc.objects[ds["dataset_uuid"]][:2] == ("销售月汇总", env.lina.uid)
    assert await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}") == ds


@pytest.mark.parametrize(
    ("over", "code", "said"),
    [
        ({"name": "  "}, "NAME_REQUIRED", "请填写名称"),
        ({"conn_uuid": None}, "CONNECTION_REQUIRED", "请选择数据源"),
        ({"query": "SELECT 1 AS a, 2 AS a"}, "DUPLICATE_COLUMN", "两列都叫 a"),
        ({"metrics": [{"name": "", "expr": "COUNT(*)"}]}, "NAME_REQUIRED", "请填写指标名称"),
        ({"metrics": [{"name": "a", "expr": "COUNT(*)"}] * 2}, "DUPLICATE_METRIC", "「a」重复"),
        ({"metrics": [{"name": "甲", "expr": "amount"}]}, "EXPR_INVALID", "指标「甲」：[amount]"),
        (
            {"metrics": [{"name": f"m{i}", "expr": "COUNT(*)"} for i in range(31)]},
            "TOO_MANY_METRICS",
            "最多 30 个指标",
        ),
    ],
)
async def test_what_cannot_be_saved(env: Env, over: dict[str, Any], code: str, said: str) -> None:
    body = env.own(await _dw(env), fields=[], metrics=[], name="新的") | over
    out = await env.call(env.lina, "POST", "/datasets", body, status=422)
    assert (out["code"], said in out["message"]) == (code, True), out
    assert (await env.call(env.lina, "GET", "/datasets"))["total"] == 0


async def test_names_are_not_used_twice(env: Env) -> None:
    conn = await _dw(env)
    await env.add_dataset(conn, name="销售")
    out = await env.call(env.lina, "POST", "/datasets", env.own(conn, name=" 销售 "), status=409)
    assert (out["code"], out["message"]) == ("NAME_TAKEN", "名称已存在")


async def test_a_new_query_keeps_the_fields_and_metrics_that_are_still_there(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), name="销售")
    was = {m["name"]: m["metric_uuid"] for m in ds["metrics"]}
    kept = [m for m in ds["metrics"] if m["name"] in ("销售额", "成本")]
    renamed = [
        {k: m[k] for k in ("metric_uuid", "name", "expr", "unit")} | {"unit": "元"} for m in kept
    ]
    sql = "SELECT stat_month, region, amount, cost, amount - cost AS profit FROM dws_sales_m"
    fields = [{"code": "amount", "label": "金额"}]
    out = await env.change(ds, env.lina, query=sql, metrics=renamed, fields=fields)
    assert [(f["code"], f["label"]) for f in out["fields"]] == [
        ("stat_month", "统计月份"),
        ("region", "大区"),
        ("amount", "金额"),
        ("cost", "成本"),
        ("profit", "profit"),
    ]
    assert {m["name"]: m["metric_uuid"] for m in out["metrics"]} == {
        n: was[n] for n in ("销售额", "成本")
    }
    assert {m["unit"] for m in out["metrics"]} == {"元"}
    assert out["version"] == ds["version"] + 1
    r = await env.http.put(
        f"/v1/datasets/{ds['dataset_uuid']}",
        json={**env.own(ds["conn_uuid"]), "version": ds["version"]},
        headers=env.as_(env.lina),
    )
    assert (r.status_code, r.json()["code"]) == (409, "VERSION_CONFLICT")


async def test_the_kind_of_source_is_fixed(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env))
    body = env.own(ds["conn_uuid"], origin="view", version=ds["version"])
    url = f"/datasets/{ds['dataset_uuid']}"
    out = await env.call(env.lina, "PUT", url, body, status=422)
    assert out["code"] == "ORIGIN_FIXED"
    other = await env.add_dw(name="另一个库")
    moved = await env.change(ds, env.lina, conn_uuid=other["conn_uuid"])
    assert moved["source_names"] == ["另一个库"]


async def test_only_an_owner_opens_a_private_dataset(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), name="销售")
    uid = ds["dataset_uuid"]
    env.uc.grant(env.zhang, uid)
    env.uc.grant(env.wang, uid)
    seen = await env.call(env.zhang, "GET", f"/datasets/{uid}")
    assert (seen["owned"], seen["locked"]) == (False, None)
    r = await env.http.put(
        f"/v1/datasets/{uid}",
        json={**env.own(ds["conn_uuid"]), "visibility": "public", "version": ds["version"]},
        headers=env.as_(env.zhang),
    )
    assert (r.status_code, r.json()["code"]) == (403, "OWNER_ONLY")
    opened = await env.change(ds, env.lina, visibility="public")
    assert (opened["visibility"], opened["owned"]) == ("public", False)
    assert uid not in env.uc.objects and uid not in env.wang.datasets

    closed = await env.change(opened, env.zhang, visibility="private")
    assert (closed["readable"], closed["owned"]) == (True, True)
    assert env.uc.objects[uid][1] == env.zhang.uid
    out = await env.call(env.lina, "GET", f"/datasets/{uid}", status=403)
    assert out["message"] == "没有数据权限，请联系 张伟 授权"


async def test_who_can_change_a_dataset(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), name="销售")
    uid = ds["dataset_uuid"]

    async def seen(who: Person) -> dict[str, Any]:
        return (await env.call(who, "GET", "/datasets"))["items"][0]

    for who, said, removable in (
        (env.wang, "没有「报表配置」角色", False),
        (env.zhang, "没有数据权限，请联系 李娜 授权", False),
        (env.lina, None, True),
    ):
        one = await seen(who)
        assert (one["locked"], one["removable"]) == (said, removable)
    for who, code in ((env.wang, "MANAGER_ONLY"), (env.zhang, "NO_DATA_PERMISSION")):
        body = {**env.own(ds["conn_uuid"]), "version": ds["version"]}
        out = await env.call(who, "PUT", f"/datasets/{uid}", body, status=403)
        assert out["code"] == code
        out = await env.call(who, "DELETE", f"/datasets/{uid}", status=403)
        assert out["code"] == code


async def test_a_dataset_in_use_can_be_deleted(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), visibility="public")
    d = await env.call(env.lina, "POST", "/dashboards", {"name": "看板"}, status=201)
    chart = {
        "title": "销售额",
        "query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "销售额")]},
        "view": {"type": "Kpi"},
        "version": d["version"],
    }
    url = f"/dashboards/{d['dashboard_uuid']}"
    await env.call(env.lina, "POST", f"{url}/charts", chart, status=201)
    (made,) = (await env.call(env.lina, "GET", url))["charts"]
    assert (await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}"))["charts"] == 1
    await env.call(env.lina, "DELETE", f"/datasets/{ds['dataset_uuid']}", status=204)
    await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}", status=404)
    asked = {"dashboard": d["dashboard_uuid"], "chart": made["chart_uuid"]}
    out = await env.call(env.lina, "POST", "/query", asked)
    assert out["failure"]["code"] == "DATASET_DELETED"


async def test_rows_follow_the_permission_of_the_dataset(env: Env) -> None:
    ds = await env.add_dataset(await _dw(env), name="销售")
    url = f"/datasets/{ds['dataset_uuid']}/rows"
    out = await env.call(env.wang, "GET", url)
    assert (out["ok"], out["failure"]["code"]) == (False, "NO_PERMISSION")
    env.uc.grant(env.wang, ds["dataset_uuid"])
    out = await env.call(env.wang, "GET", url)
    assert out["ok"] and [c["title"] for c in out["columns"]][:2] == ["统计月份", "大区"]
    assert (len(out["rows"]), out["rows"][0][0], out["current"]) == (92, "2026-11-01", [])


async def test_list_pages_and_filters(env: Env) -> None:
    conn = await _dw(env)
    await env.add_dataset(conn, name="A 公开", visibility="public")
    shared = await env.add_dataset(conn, name="B 授权给王磊")
    await env.add_dataset(conn, name="C 没授权")
    env.uc.grant(env.wang, shared["dataset_uuid"])

    async def ls(**params: object) -> tuple[list[str], int]:
        out = await env.call(env.wang, "GET", "/datasets", **params)
        return [x["name"] for x in out["items"]], out["total"]

    assert await ls() == (["A 公开", "B 授权给王磊", "C 没授权"], 3)
    assert await ls(size=2, page=2) == (["C 没授权"], 3)
    assert await ls(readable="yes", size=1) == (["A 公开"], 2)
    assert await ls(visibility="private") == (["B 授权给王磊", "C 没授权"], 2)
    assert await ls(origin="own") == await ls()
    assert await ls(origin="view") == ([], 0)
    assert await ls(q="授权给") == (["B 授权给王磊"], 1)
    assert await ls(q="_") == ([], 0)
    assert await ls(q="%") == ([], 0)
    assert (await ls(sort="updated"))[0][0] == "C 没授权"
