from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from atlas_report.query.promql import Grid
from conftest import NOW, Env
from fake_prom import FakePrometheus

SH = ZoneInfo("Asia/Shanghai")
PROM = {"name": "机房监控", "kind": "prometheus", "host": "prom.test", "port": 9090}
MEMORY = {
    "name": "内存使用率",
    "expr": "container_memory_ratio",
    "unit": "",
    "rollup": "max",
}


def const(value: float) -> Callable[[float], float]:
    return lambda _: value


async def add_conn(env: Env, **over: Any) -> dict[str, Any]:
    r = await env.http.post("/v1/connections", json={**PROM, **over}, headers=env.as_(env.lina))
    assert r.status_code == 201, r.text
    return r.json()["connection"]


def draft(conn: str, *metrics: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {
        "name": "容器",
        "visibility": "public",
        "origin": "own",
        "conn_uuid": conn,
        "metrics": list(metrics or (MEMORY,)),
        **over,
    }


async def add_dataset(env: Env, prom: FakePrometheus, *metrics: dict[str, Any]) -> dict[str, Any]:
    if not prom.lines:
        prom.lines = [
            ({"__name__": "x", "service": "report", "pod": "report-1"}, const(0.4)),
            ({"service": "agent", "pod": "agent-1"}, const(0.9)),
        ]
    body = draft((await add_conn(env))["conn_uuid"], *metrics)
    ds = await env.call(env.lina, "POST", "/datasets", body, status=201)
    prom.asked.clear()
    return ds


async def run(env: Env, ds: dict[str, Any], **query: Any) -> dict[str, Any]:
    body = {
        "query": {
            "dataset": ds["dataset_uuid"],
            "metrics": [m["metric_uuid"] for m in ds["metrics"]],
            **query,
        }
    }
    r = await env.http.post("/v1/query", json=body, headers=env.as_(env.wang))
    assert r.status_code == 200, r.text
    return r.json()


async def test_connect_without_login(env: Env, prom: FakePrometheus) -> None:
    conn = await add_conn(env)
    assert (conn["server_version"], conn["writable"], conn["account"]) == (
        "Prometheus 3.13.7",
        None,
        "",
    )
    assert set(prom.hosts) == {"prom.test:9090"}


async def test_connect_with_login(env: Env, prom: FakePrometheus) -> None:
    prom.login = ("reader", "demo_pass")
    headers = env.as_(env.lina)
    r = await env.http.post("/v1/connections", json=PROM, headers=headers)
    assert r.status_code == 422
    assert r.json()["details"]["report"]["failure"] == "auth_failed"

    r = await env.http.post("/v1/connections", json={**PROM, "account": "reader"}, headers=headers)
    assert r.json()["code"] == "PASSWORD_REQUIRED"

    conn = await add_conn(env, account="reader", password="demo_pass")
    url = f"/v1/connections/{conn['conn_uuid']}"
    edit = {**PROM, "account": "reader", "name": "改名", "version": conn["version"]}
    r = await env.http.put(url, json=edit, headers=headers)
    assert r.status_code == 200, r.text
    version = r.json()["connection"]["version"]
    r = await env.http.put(url, json={**edit, "account": "", "version": version}, headers=headers)
    assert r.json()["code"] == "CONNECTION_TEST_FAILED"


async def test_connect_unreachable_or_inside_platform(env: Env, prom: FakePrometheus) -> None:
    prom.down = True
    r = await env.http.post("/v1/connections/test", json=PROM, headers=env.as_(env.lina))
    assert r.json()["failure"] == "unreachable"
    inside = {**PROM, "host": "svc.test"}
    r = await env.http.post("/v1/connections/test", json=inside, headers=env.as_(env.lina))
    assert r.json()["failure"] == "unsafe_address"


async def test_sql_kinds_still_need_database_and_account(env: Env) -> None:
    body = {**PROM, "kind": "postgresql", "password": "demo_pass"}
    r = await env.http.post("/v1/connections", json=body, headers=env.as_(env.lina))
    assert r.status_code == 422


async def test_each_kind_of_source_lists_what_it_has(env: Env) -> None:
    prom_conn, sql_conn = (await add_conn(env))["conn_uuid"], (await env.add_dw())["conn_uuid"]
    for path in (f"/connections/{prom_conn}/tables", f"/connections/{sql_conn}/metrics"):
        out = await env.call(env.lina, "GET", path, status=422)
        assert out["code"] == "CONNECTION_KIND_MISMATCH"
    found = await env.call(env.lina, "GET", f"/connections/{prom_conn}/metrics", q="memory")
    assert found == {
        "data": [{"name": "node_memory_MemTotal_bytes", "type": "gauge", "help": "Memory"}],
        "total": 1,
    }


async def test_dataset_fields_are_labels(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    assert (ds["origin"], ds["promql"], ds["query"]) == ("own", True, "")
    assert (ds["time_grain"], ds["source_names"]) == ("minute", ["机房监控"])
    assert [(f["code"], f["label"], f["kind"]) for f in ds["fields"]] == [
        ("__time__", "时间", "time"),
        ("pod", "pod", "dimension"),
        ("service", "service", "dimension"),
    ]
    (m,) = ds["metrics"]
    assert (m["expr"], m["rollup"]) == ("container_memory_ratio", "max")


async def test_new_labels_join_and_old_ones_stay(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    prom.lines = [({"service": "agent", "node": "n1"}, const(1))]
    (kept,) = ds["metrics"]
    known = {k: kept[k] for k in ("metric_uuid", "name", "expr", "unit", "rollup")}
    out = await env.change(ds, env.lina, metrics=[known, {**MEMORY, "name": "CPU"}])
    assert [f["code"] for f in out["fields"]] == ["__time__", "pod", "service", "node"]
    assert out["metrics"][0]["metric_uuid"] == kept["metric_uuid"]


async def test_trying_a_query_shows_what_it_finds(env: Env, prom: FakePrometheus) -> None:
    prom.lines = [({"service": f"s{i:03}"}, const(i)) for i in range(120)]
    conn = (await add_conn(env))["conn_uuid"]
    body = {"origin": "own", "conn_uuid": conn, "query": "up"}
    out = await env.call(env.lina, "POST", "/datasets/run", body)
    assert [(c["name"], c["type"]) for c in out["columns"]] == [
        ("service", "text"),
        ("value", "number"),
    ]
    assert (len(out["rows"]), out["more"]) == (100, True)
    prom.error = (400, "bad_data", 'invalid parameter "query": 1:5: parse error: unclosed (')
    out = await env.call(env.lina, "POST", "/datasets/run", body, status=422)
    assert (out["code"], "unclosed (" in out["message"]) == ("SQL_REFUSED", True)
    out = await env.call(env.lina, "POST", "/datasets/run", {**body, "query": " "}, status=422)
    assert out["message"] == "请填写 PromQL"


async def test_measuring_says_how_many_objects(env: Env, prom: FakePrometheus) -> None:
    prom.lines = [
        ({"service": "a", "__metric__": "0"}, const(3)),
        ({"service": "b", "__metric__": "0"}, const(4)),
        ({"__metric__": "1"}, const(7)),
    ]
    conn = (await add_conn(env))["conn_uuid"]
    body = draft(conn, MEMORY, {**MEMORY, "name": "合计"}, {**MEMORY, "expr": " "})
    many, one, empty = await env.call(env.lina, "POST", "/datasets/measure", body)
    assert (many["objects"], many["value"]) == (2, None)
    assert (one["objects"], one["value"]) == (1, 7)
    assert empty["error"] == "请填写 PromQL"


@pytest.mark.parametrize(
    ("metrics", "code", "said"),
    [
        ([], "METRIC_REQUIRED", "至少需要一个指标"),
        ([{**MEMORY, "expr": "  "}], "EXPR_INVALID", "指标「内存使用率」：请填写 PromQL"),
        ([{**MEMORY, "expr": "sum("}], "EXPR_INVALID", "PromQL 错误：1:5: parse error"),
    ],
)
async def test_bad_metric_is_refused(
    env: Env, prom: FakePrometheus, metrics: list[dict[str, Any]], code: str, said: str
) -> None:
    conn = (await add_conn(env))["conn_uuid"]
    prom.error = (400, "bad_data", 'invalid parameter "query": 1:5: parse error: unclosed (')
    body = draft(conn, metrics=metrics)
    out = await env.call(env.lina, "POST", "/datasets", body, status=422)
    assert (out["code"], said in out["message"]) == (code, True), out


async def test_scalar_result_is_refused(env: Env, prom: FakePrometheus) -> None:
    conn = (await add_conn(env))["conn_uuid"]
    prom.scalar = True
    out = await env.call(env.lina, "POST", "/datasets", draft(conn), status=422)
    assert (out["code"], "带标签的序列" in out["message"]) == ("EXPR_INVALID", True)


async def test_line_over_the_last_hour(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    out = await run(env, ds, dims=[{"field": "__time__"}, {"field": "service"}])
    (asked,) = prom.asked
    assert asked.promql == (
        "label_replace(max_over_time((max by (service) ((\ncontainer_memory_ratio\n)))[30s:30s]),"
        ' "__metric__", "0", "", "")'
    )
    assert (asked.end, asked.step) == (NOW.timestamp(), 30)
    rows = out["result"]["rows"]
    assert len(rows) == 240
    assert rows[:2] == [
        ["2026-12-09 09:00:00", "agent", 0.9],
        ["2026-12-09 09:00:00", "report", 0.4],
    ]
    assert rows[-1][0] == "2026-12-09 09:59:30"


async def test_gap_stays_empty(env: Env, prom: FakePrometheus) -> None:
    down, up = (NOW - timedelta(minutes=m) for m in (30, 20))
    prom.lines = [
        (
            {"service": "agent"},
            lambda t: None if down.timestamp() < t <= up.timestamp() else 0.5,
        )
    ]
    ds = await add_dataset(env, prom)
    rows = (await run(env, ds, dims=[{"field": "__time__"}]))["result"]["rows"]
    empty = [t for t, v in rows if v is None]
    assert (len(rows), len(empty), empty[0], empty[-1]) == (
        120,
        20,
        "2026-12-09 09:30:00",
        "2026-12-09 09:39:30",
    )


async def test_top_keeps_highest_lines(env: Env, prom: FakePrometheus) -> None:
    prom.lines = [({"service": f"s{i}"}, const(i / 10)) for i in range(9)]
    ds = await add_dataset(env, prom)
    out = await run(env, ds, dims=[{"field": "__time__"}, {"field": "service"}], top=3)
    assert [r[1] for r in out["result"]["rows"][:3]] == ["s6", "s7", "s8"]
    assert out["result"]["truncated"] is False


async def test_lines_are_not_cut_by_the_chart_limit(env: Env, prom: FakePrometheus) -> None:
    prom.lines = [({"service": f"s{i:02}"}, const(i)) for i in range(50)]
    ds = await add_dataset(env, prom)
    by_time = [{"field": "__time__"}, {"field": "service"}]
    out = (await run(env, ds, dims=by_time, limit=300, top=5))["result"]
    assert (len(out["rows"]), out["truncated"]) == (5 * 120, False)
    out = (await run(env, ds, dims=by_time))["result"]
    assert (len(out["rows"]), out["truncated"], out["limit"]) == (5000 // 120 * 120, True, 5000)
    assert out["rows"][0][1] == "s09"
    out = (await run(env, ds, dims=[{"field": "service"}], limit=10))["result"]
    assert (len(out["rows"]), out["truncated"]) == (10, True)


async def test_current_values_sorted(env: Env, prom: FakePrometheus) -> None:
    prom.lines = [
        ({"service": "a"}, const(0.2)),
        ({"service": "b"}, const(0.8)),
        ({"service": "c"}, lambda _: "NaN"),
    ]
    ds = await add_dataset(env, prom)
    out = await run(env, ds, dims=[{"field": "service"}], sort={"by": "m0", "dir": "desc"})
    assert out["result"]["rows"] == [["b", 0.8], ["a", 0.2], ["c", None]]
    assert prom.asked[0].end is None


async def test_metrics_share_one_request(env: Env, prom: FakePrometheus) -> None:
    used = {"name": "用量", "expr": "used  # 注释", "unit": "字节", "rollup": "sum"}
    ds = await add_dataset(env, prom, MEMORY, used)
    assert [m["data_type"] for m in ds["metrics"]] == ["decimal", "bytes"]
    prom.asked.clear()
    prom.lines = [
        ({"service": "a", "__metric__": "0"}, const(0.5)),
        ({"service": "a", "__metric__": "1"}, const(2048)),
        ({"service": "b", "__metric__": "1"}, const(1024)),
    ]
    out = await run(env, ds, dims=[{"field": "service"}])
    assert out["result"]["rows"] == [["a", 0.5, 2048], ["b", None, 1024]]
    (asked,) = prom.asked
    assert "sum by (service) ((\nused  # 注释\n))" in asked.promql


async def test_filter_values_are_quoted(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    odd = 'a"} or up{x="$1'
    await run(
        env,
        ds,
        filters=[
            {"field": "service", "op": "in", "values": ["agent", odd]},
            {"field": "pod", "op": "not_in", "values": ["p-1"]},
        ],
    )
    text = prom.asked[0].promql
    assert 'label_replace(vector(1), "service", "agent", "", "")' in text
    assert r'"a\"} or up{x=\"$$1"' in text
    assert "unless on (pod)" in text


async def test_no_data(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    prom.lines = []
    assert (await run(env, ds, dims=[{"field": "__time__"}]))["result"]["rows"] == []
    assert (await run(env, ds))["result"]["rows"] == [[None]]


async def test_failures_say_why(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    for error, code in (
        ((422, "execution", "many-to-many matching not allowed"), "METRIC_BROKEN"),
        ((503, "timeout", "query timed out"), "TIMEOUT"),
        ((500, "internal", "boom"), "FAILED"),
    ):
        prom.error = error
        assert (await run(env, ds))["failure"]["code"] == code
    prom.error, prom.down = None, True
    out = await run(env, ds)
    assert out["failure"]["code"] == "UNREACHABLE"
    (conn,) = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert conn["status"] == "unreachable"


async def test_query_rules(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    out = await run(env, ds, dims=[{"field": "__time__", "grain": "day"}])
    assert out["failure"]["code"] == "BAD_QUERY"
    out = await run(env, ds, dims=[{"field": "__time__"}], metrics=[])
    assert out["failure"]["code"] == "BAD_QUERY"
    sales = await env.add_dataset((await env.add_dw())["conn_uuid"], visibility="public")
    out = await run(env, sales, top=3)
    assert out["failure"]["code"] == "BAD_QUERY"


async def test_values_and_current_rows(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    body = {"dataset": ds["dataset_uuid"], "field": "service"}
    out = await env.call(env.lina, "POST", "/query/values", body)
    assert out["values"] == ["agent", "report"]
    assert "[1d:30m]" in prom.asked[-1].promql
    out = await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}/rows")
    assert [(x["object"], x["metric"], x["value"]) for x in out["current"]] == [
        ("agent-1 · agent", "内存使用率", 0.9),
        ("report-1 · report", "内存使用率", 0.4),
    ]


async def test_board_time_filter(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    headers = env.as_(env.lina)
    d = (await env.http.post("/v1/dashboards", json={"name": "机房"}, headers=headers)).json()
    metric = ds["metrics"][0]["metric_uuid"]
    query = {
        "dataset": ds["dataset_uuid"],
        "dims": [{"field": "__time__"}],
        "metrics": [metric],
    }
    kpi = {**query, "dims": []}
    doc = {
        "name": "机房",
        "charts": [
            {"title": "线", "query": query, "view": {"type": "Line"}},
            {"title": "数", "query": kpi, "view": {"type": "Kpi", "options": {"compare": "pop"}}},
        ],
        "filters": [
            {
                "kind": "time",
                "title": "时间",
                "props": {"grain": "minute", "default": "24h"},
            }
        ],
        "version": d["version"],
    }
    r = await env.http.put(f"/v1/dashboards/{d['dashboard_uuid']}", json=doc, headers=headers)
    d = r.json()
    fid = d["filters"][0]["filter_uuid"]
    line, number = (c["chart_uuid"] for c in d["charts"])

    async def ask(chart: str, value: Any = None, **extra: Any) -> dict[str, Any]:
        body = {
            "dashboard": d["dashboard_uuid"],
            "chart": chart,
            "filters": {fid: value} if value else {},
            **extra,
        }
        return (await env.http.post("/v1/query", json=body, headers=headers)).json()

    await ask(line)
    assert (prom.asked[-1].step, prom.asked[-1].end) == (300, NOW.timestamp())
    out = await ask(line, {"from": "2026-12-09T08:00", "to": "2026-12-09T08:29"})
    rows = out["result"]["rows"]
    assert (rows[0][0], rows[-1][0]) == ("2026-12-09 08:00:00", "2026-12-09 08:29:30")
    out = await ask(line, {"from": "2026-12-10T08:00", "to": "2026-12-10T09:00"})
    assert out["failure"]["code"] == "BAD_QUERY"
    prom.asked.clear()
    await ask(number)
    assert [a.start for a in prom.asked] == [
        NOW.timestamp(),
        (NOW - timedelta(days=1)).timestamp(),
    ]
    prom.asked.clear()
    out = await ask(number, variant="spark")
    assert len(out["result"]["rows"]) == 288


@pytest.mark.parametrize(
    ("hours", "step", "count"),
    [(1, 30, 120), (24, 300, 288), (24 * 7, 3600, 168), (24 * 15, 7200, 180)],
)
def test_grid_width(hours: int, step: int, count: int) -> None:
    grid = Grid.over(NOW - timedelta(hours=hours), NOW)
    assert (grid.step, grid.count) == (step, count)
    assert grid.resolution == 30


def test_grid_aligns_to_local_time() -> None:
    now = datetime(2026, 12, 9, 10, 7, 13, tzinfo=SH)
    texts = Grid.over(now - timedelta(days=200), now).texts(now)
    assert texts[0] == "2026-05-23 00:00"
    assert texts[-1] == "2026-12-09 00:00"
    texts = Grid.over(now - timedelta(days=1), now).texts(now)
    assert (texts[0], texts[-1]) == ("2026-12-08 10:05", "2026-12-09 10:05")
