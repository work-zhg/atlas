from __future__ import annotations

import io
from typing import Any

from conftest import Env
from fake_dw import FakeWarehouse
from openpyxl import load_workbook


async def _board(env: Env) -> dict[str, Any]:
    conn = await env.add_dw()
    sales = await env.add_dataset(conn["conn_uuid"], name="销售月汇总", visibility="public")
    hr = await env.add_dataset(conn["conn_uuid"], table="dws_hr_cost_m", name="人力成本")
    r = await env.http.post(
        f"/v1/datasets/{sales['dataset_uuid']}/metrics",
        json={
            "name": "毛利率",
            "data_type": "percent",
            "expr": "SUM([毛利]) / SUM([销售额])",
            "version": sales["version"],
        },
        headers=env.as_(env.lina),
    )
    sales = r.json()
    d = (
        await env.http.post("/v1/dashboards", json={"name": "经营看板"}, headers=env.as_(env.lina))
    ).json()
    doc = {
        "name": "经营看板",
        "group": "销售",
        "filters": [
            {"kind": "time", "title": "时间", "props": {"grain": "month", "default": "ytd"}},
            {"kind": "dimension", "title": "大区", "field_code": "region", "props": {}},
        ],
        "charts": [
            {
                "title": "销售额",
                "query": {
                    "dataset": sales["dataset_uuid"],
                    "metrics": [env.metric(sales, "销售额")],
                },
                "view": {"type": "Kpi", "options": {"compare": "yoy", "spark": True}},
                "width": 3,
            },
            {
                "title": "月度销售额（按渠道）",
                "query": {
                    "dataset": sales["dataset_uuid"],
                    "dims": [{"field": "stat_month", "grain": "month"}, {"field": "channel"}],
                    "metrics": [env.metric(sales, "销售额")],
                },
                "view": {"type": "Line"},
                "width": 9,
            },
            {
                "title": "人力成本",
                "query": {"dataset": hr["dataset_uuid"], "metrics": [env.metric(hr, "人力成本")]},
                "view": {"type": "Kpi"},
                "width": 4,
            },
        ],
        "version": d["version"],
    }
    r = await env.http.put(
        f"/v1/dashboards/{d['dashboard_uuid']}", json=doc, headers=env.as_(env.lina)
    )
    assert r.status_code == 200, r.text
    d = r.json()
    r = await env.http.post(
        f"/v1/dashboards/{d['dashboard_uuid']}/publish",
        json={"published": True, "version": d["version"]},
        headers=env.as_(env.lina),
    )
    d = r.json()
    return {"conn": conn, "sales": sales, "hr": hr, "board": d}


def _chart(board: dict[str, Any], title: str) -> str:
    return next(c["chart_uuid"] for c in board["charts"] if c["title"] == title)


def _filter(board: dict[str, Any], title: str) -> str:
    return next(f["filter_uuid"] for f in board["filters"] if f["title"] == title)


async def _q(env: Env, who: Any, **body: Any) -> dict[str, Any]:
    r = await env.http.post("/v1/query", json=body, headers=env.as_(who))
    assert r.status_code == 200, r.text
    return r.json()


async def test_board_filters_and_cache(env: Env) -> None:
    s = await _board(env)
    board = s["board"]
    line = _chart(board, "月度销售额（按渠道）")
    region = _filter(board, "大区")
    out = await _q(
        env, env.wang, dashboard=board["dashboard_uuid"], chart=line, filters={region: ["华东"]}
    )
    assert out["ok"], out
    res = out["result"]
    assert [c["key"] for c in res["columns"]] == ["d0", "d1", "m0"]
    months = sorted({r[0] for r in res["rows"]})
    assert months[0] == "2026-01" and months[-1] == "2026-11" and len(months) == 11
    assert res["cached"] is False
    row = next(r for r in res["rows"] if r[0] == "2026-01" and r[1] == "直销")
    assert row[2] == (160 + 12) * 1000
    again = await _q(
        env, env.lina, dashboard=board["dashboard_uuid"], chart=line, filters={region: ["华东"]}
    )
    assert again["result"]["cached"] is True
    assert again["result"]["rows"] == res["rows"]


async def test_private_dataset_needs_data_permission(env: Env) -> None:
    s = await _board(env)
    board = s["board"]
    hr_chart = _chart(board, "人力成本")
    out = await _q(env, env.wang, dashboard=board["dashboard_uuid"], chart=hr_chart)
    assert out["ok"] is False
    assert out["failure"]["code"] == "NO_PERMISSION"
    assert out["failure"]["details"]["ask"] == ["李娜"]
    out = await _q(env, env.zhang, dashboard=board["dashboard_uuid"], chart=hr_chart)
    assert out["failure"]["code"] == "NO_PERMISSION"
    env.uc.grant(env.wang, s["hr"]["dataset_uuid"])
    out = await _q(env, env.wang, dashboard=board["dashboard_uuid"], chart=hr_chart)
    assert out["ok"] is True


async def test_kpi_compare_and_spark(env: Env) -> None:
    s = await _board(env)
    board = s["board"]
    kpi = _chart(board, "销售额")
    out = await _q(env, env.wang, dashboard=board["dashboard_uuid"], chart=kpi)
    res = out["result"]
    assert len(res["rows"]) == 1
    assert res["compare_rows"] is not None and len(res["compare_rows"]) == 1
    assert res["rows"][0][0] > res["compare_rows"][0][0]
    spark = await _q(env, env.wang, dashboard=board["dashboard_uuid"], chart=kpi, variant="spark")
    rows = spark["result"]["rows"]
    assert [r[0] for r in rows] == [f"2026-{m:02d}" for m in range(1, 12)]


async def test_draft_preview_and_skipped_filters(env: Env) -> None:
    s = await _board(env)
    board = s["board"]
    hr = s["hr"]
    env.uc.grant(env.lina, hr["dataset_uuid"])
    out = await _q(
        env,
        env.lina,
        dashboard=board["dashboard_uuid"],
        query={
            "dataset": hr["dataset_uuid"],
            "dims": [{"field": "dept"}],
            "metrics": [env.metric(hr, "人力成本")],
        },
        filters={_filter(board, "大区"): ["华东"]},
    )
    assert out["ok"], out
    assert [x["title"] for x in out["skipped"]] == ["大区"]
    assert {r[0] for r in out["result"]["rows"]} == {"研发中心", "销售部"}


async def test_field_changed_does_not_query(env: Env, dw: FakeWarehouse) -> None:
    s = await _board(env)
    sales = s["sales"]
    dw.tables["dws_sales_m"].rename_column("amount", "amount_tax")
    out = await _q(
        env,
        env.lina,
        query={"dataset": sales["dataset_uuid"], "metrics": [env.metric(sales, "销售额")]},
    )
    assert out["failure"]["code"] == "FIELD_CHANGED"
    assert "销售额" in out["failure"]["message"]
    detail = (
        await env.http.get(f"/v1/datasets/{sales['dataset_uuid']}", headers=env.as_(env.lina))
    ).json()
    assert detail["schema"]["missing"] == ["amount"]
    out = await _q(
        env,
        env.lina,
        query={"dataset": sales["dataset_uuid"], "metrics": [env.metric(sales, "订单数")]},
    )
    assert out["ok"] is True


async def test_trial_and_values_and_preview(env: Env) -> None:
    s = await _board(env)
    sales = s["sales"]
    r = await env.http.post(
        "/v1/query/trial",
        json={
            "dataset": sales["dataset_uuid"],
            "expr": "SUM([毛利]) / SUM([销售额])",
            "by": "region",
        },
        headers=env.as_(env.lina),
    )
    out = r.json()
    assert out["ok"], out
    assert abs(out["value"] - 0.3) < 1e-6
    assert out["suggested_type"] == "percent"
    assert {g[0] for g in out["groups"]} == {"华东", "华南"}
    r = await env.http.post(
        "/v1/query/trial",
        json={"dataset": sales["dataset_uuid"], "expr": "SUM([大区])"},
        headers=env.as_(env.lina),
    )
    assert r.json()["ok"] is False and "不是数值" in r.json()["error"]
    r = await env.http.post(
        "/v1/query/values",
        json={"dataset": sales["dataset_uuid"], "field": "channel"},
        headers=env.as_(env.wang),
    )
    assert sorted(r.json()["values"]) == ["电商", "直销"]
    r = await env.http.post(
        "/v1/query/preview", json={"dataset": sales["dataset_uuid"]}, headers=env.as_(env.wang)
    )
    assert r.json()["ok"] and len(r.json()["rows"]) == 50
    assert r.json()["rows"][0][0] == "2026-11-01"


async def test_ordered_dimension(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"], table="ads_lead_funnel_m", visibility="public")
    fields = [
        {
            "code": f["code"],
            "label": f["label"],
            "kind": f["kind"],
            "hidden": f["code"] == "stage_no",
            "order_by": "stage_no" if f["code"] == "stage" else None,
        }
        for f in ds["fields"]
    ]
    r = await env.http.put(
        f"/v1/datasets/{ds['dataset_uuid']}",
        json={
            "name": ds["name"],
            "time_field": "stat_month",
            "time_grain": "month",
            "fields": fields,
            "version": ds["version"],
        },
        headers=env.as_(env.lina),
    )
    ds = r.json()
    out = await _q(
        env,
        env.wang,
        query={
            "dataset": ds["dataset_uuid"],
            "dims": [{"field": "stage"}],
            "metrics": [env.metric(ds, "数量")],
        },
    )
    assert [r[0] for r in out["result"]["rows"]] == ["线索", "商机", "签约"]


async def test_busy_when_slots_full(env: Env) -> None:
    s = await _board(env)
    conn = s["conn"]
    r = await env.http.put(
        f"/v1/connections/{conn['conn_uuid']}",
        json={
            "name": conn["name"],
            "kind": "postgresql",
            "host": "dw.test",
            "port": 5432,
            "database": conn["database"],
            "schema": "publish",
            "account": "report_ro",
            "max_concurrent": 1,
            "version": conn["version"],
        },
        headers=env.as_(env.lina),
    )
    assert r.status_code == 200, r.text
    from uuid import UUID

    from fakes import TENANT

    async with await env.rp.runner._slots.acquire(TENANT, UUID(conn["conn_uuid"]), 1, wait_s=0):
        out = await _q(
            env,
            env.lina,
            query={
                "dataset": s["sales"]["dataset_uuid"],
                "metrics": [env.metric(s["sales"], "毛利")],
            },
        )
        assert out["failure"]["code"] == "BUSY"


async def test_export_workbook(env: Env) -> None:
    s = await _board(env)
    board = s["board"]
    r = await env.http.post(
        f"/v1/dashboards/{board['dashboard_uuid']}/export",
        json={"filters": {}},
        headers=env.as_(env.wang),
    )
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["销售额", "月度销售额（按渠道）", "人力成本"]
    assert next(wb["月度销售额（按渠道）"].iter_rows(values_only=True)) == (
        "统计月份",
        "渠道",
        "销售额",
    )
    assert "无数据集「人力成本」的查看权限" in next(wb["人力成本"].iter_rows(values_only=True))[0]


async def test_waiting_for_the_source_holds_no_connection_of_our_own(
    env: Env, dw: FakeWarehouse
) -> None:
    from atlas_report.db.session import get_engine

    s = await _board(env)
    held: list[int] = []
    dw.while_querying = lambda: held.append(get_engine().sync_engine.pool.checkedout())
    board = s["board"]
    out = await _q(env, env.lina, dashboard=board["dashboard_uuid"], chart=_chart(board, "销售额"))
    assert out["ok"] is True
    sales = s["sales"]["dataset_uuid"]
    for url, body in (
        ("/v1/query/trial", {"dataset": sales, "expr": "SUM([销售额])"}),
        ("/v1/query/preview", {"dataset": sales}),
    ):
        r = await env.http.post(url, json=body, headers=env.as_(env.lina))
        assert r.json()["ok"] is True, r.text
    assert held and set(held) == {0}


async def test_a_source_that_answers_again_is_no_longer_marked_as_failed(
    env: Env, dw: FakeWarehouse
) -> None:
    s = await _board(env)
    query = {
        "dataset": s["sales"]["dataset_uuid"],
        "metrics": [env.metric(s["sales"], "毛利")],
    }

    async def status() -> str:
        rows = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
        return rows[0]["status"]

    dw.down = True
    assert (await _q(env, env.lina, query=query))["failure"]["code"] == "UNREACHABLE"
    assert await status() == "unreachable"
    dw.down = False
    assert (await _q(env, env.lina, query=query))["ok"] is True
    assert await status() == "ok"
