"""指标库（Prometheus）：连接、从 PromQL 建数据集、取数。指标库是替身（fake_prom.py）。"""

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
    "data_type": "percent",
    "expr": "container_memory_ratio",
    "rollup": "max",
}


def const(value: float) -> Callable[[float], float]:
    return lambda _: value


async def add_conn(env: Env, **over: Any) -> dict[str, Any]:
    r = await env.http.post("/v1/connections", json={**PROM, **over}, headers=env.as_(env.lina))
    assert r.status_code == 201, r.text
    return r.json()["connection"]


async def add_dataset(env: Env, prom: FakePrometheus, **over: Any) -> dict[str, Any]:
    if not prom.lines:
        prom.lines = [
            ({"__name__": "x", "service": "report", "pod": "report-1"}, const(0.4)),
            ({"service": "agent", "pod": "agent-1"}, const(0.9)),
        ]
    conn = await add_conn(env)
    r = await env.http.post(
        "/v1/datasets/promql",
        json={
            "conn_uuid": conn["conn_uuid"],
            "name": "容器",
            "visibility": "public",
            "metric": MEMORY,
            **over,
        },
        headers=env.as_(env.lina),
    )
    assert r.status_code == 201, r.text
    prom.asked.clear()
    return r.json()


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


# ── 连接


async def test_connect_without_login(env: Env, prom: FakePrometheus) -> None:
    conn = await add_conn(env)
    assert (conn["server_version"], conn["writable"], conn["account"]) == (
        "Prometheus 3.13.7",
        None,
        "",
    )
    # 直连检查过的 IP，Host 头还是填的那个
    assert set(prom.hosts) == {"prom.test:9090"}


async def test_connect_with_login(env: Env, prom: FakePrometheus) -> None:
    prom.login = ("reader", "demo_pass")
    headers = env.as_(env.lina)
    r = await env.http.post("/v1/connections", json=PROM, headers=headers)
    assert r.status_code == 422
    assert r.json()["details"]["report"]["failure"] == "auth_failed"

    # 填了账号就要填密码
    r = await env.http.post("/v1/connections", json={**PROM, "account": "reader"}, headers=headers)
    assert r.json()["code"] == "PASSWORD_REQUIRED"

    conn = await add_conn(env, account="reader", password="demo_pass")
    url = f"/v1/connections/{conn['conn_uuid']}"
    # 改名不用再填密码；去掉账号就按不登录连，这台不让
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


async def test_metrics_store_has_no_tables(env: Env) -> None:
    headers = env.as_(env.lina)
    prom_conn, sql_conn = await add_conn(env), await env.add_dw()
    r = await env.http.get(f"/v1/connections/{prom_conn['conn_uuid']}/tables", headers=headers)
    assert r.json()["code"] == "CONNECTION_KIND_MISMATCH"
    r = await env.http.post(
        f"/v1/connections/{sql_conn['conn_uuid']}/promql", json={"expr": "up"}, headers=headers
    )
    assert r.json()["code"] == "CONNECTION_KIND_MISMATCH"


# ── 数据集


async def test_dataset_fields_are_labels(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    assert (ds["source"], ds["table"], ds["time_grain"]) == ("promql", "", "minute")
    fields = [(f["code"], f["label"], f["kind"]) for f in ds["fields"]]
    assert fields == [
        ("__time__", "时间", "time"),
        ("pod", "pod", "dimension"),
        ("service", "service", "dimension"),
    ]
    (m,) = ds["metrics"]
    assert (m["expr"], m["rollup"]) == ("container_memory_ratio", "max")


async def test_new_labels_join_and_removed_ones_stay_out(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    url, headers = f"/v1/datasets/{ds['dataset_uuid']}", env.as_(env.lina)
    r = await env.http.delete(f"{url}/fields/pod?version={ds['version']}", headers=headers)
    ds = r.json()
    # 删掉的标签不会因为加指标又回来；新指标带的新标签自动加上
    prom.lines = [({"service": "agent", "pod": "agent-1", "node": "n1"}, const(1))]
    body = {**MEMORY, "name": "CPU", "version": ds["version"]}
    ds = (await env.http.post(f"{url}/metrics", json=body, headers=headers)).json()
    assert [f["code"] for f in ds["fields"]] == ["__time__", "service", "node"]
    assert ds["schema"]["ignored"] == ["pod"]
    # 想要时再加回来
    r = await env.http.post(
        f"{url}/columns/pod/accept", json={"version": ds["version"]}, headers=headers
    )
    assert [f["code"] for f in r.json()["fields"]] == ["__time__", "service", "node", "pod"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"expr": "sum("}, "EXPR_INVALID"),
        ({"rollup": None}, "ROLLUP_REQUIRED"),
        ({"expr": "   "}, "EXPR_INVALID"),
    ],
)
async def test_bad_metric_is_refused(
    env: Env, prom: FakePrometheus, change: dict[str, Any], code: str
) -> None:
    ds = await add_dataset(env, prom)
    if change.get("expr") == "sum(":
        prom.error = (
            400,
            "bad_data",
            'invalid parameter "query": 1:5: parse error: unclosed left parenthesis',
        )
    body = {**MEMORY, "name": "另一个", **change, "version": ds["version"]}
    r = await env.http.post(
        f"/v1/datasets/{ds['dataset_uuid']}/metrics", json=body, headers=env.as_(env.lina)
    )
    assert (r.status_code, r.json()["code"]) == (422, code)
    if prom.error:
        assert r.json()["message"] == "PromQL 不对：1:5: parse error: unclosed left parenthesis"


async def test_scalar_result_is_refused(env: Env, prom: FakePrometheus) -> None:
    conn = await add_conn(env)
    prom.scalar = True
    r = await env.http.post(
        f"/v1/connections/{conn['conn_uuid']}/promql",
        json={"expr": "1"},
        headers=env.as_(env.lina),
    )
    assert r.json()["code"] == "EXPR_INVALID"


async def test_field_kind_and_time_are_fixed(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    url, headers = f"/v1/datasets/{ds['dataset_uuid']}", env.as_(env.lina)
    base = {
        "name": "容器",
        "time_field": "__time__",
        "time_grain": "minute",
        "version": ds["version"],
    }
    field = {"code": "service", "label": "服务", "kind": "number"}
    r = await env.http.put(url, json={**base, "fields": [field]}, headers=headers)
    assert r.json()["code"] == "FIELD_KIND_FIXED"
    r = await env.http.put(url, json={**base, "time_field": None}, headers=headers)
    assert r.json()["code"] == "BAD_TIME_FIELD"
    r = await env.http.delete(f"{url}/fields/__time__?version={ds['version']}", headers=headers)
    assert r.json()["code"] == "BAD_TIME_FIELD"
    field["kind"] = "dimension"
    r = await env.http.put(url, json={**base, "fields": [field]}, headers=headers)
    assert r.status_code == 200, r.text


async def test_schema_check_skips_metrics_datasets(env: Env, prom: FakePrometheus) -> None:
    """定时核对只看从表建的：指标库没有表结构，核对了会把字段全标成「已变」。"""
    ds = await add_dataset(env, prom)
    url = f"/v1/datasets/{ds['dataset_uuid']}"
    r = await env.http.post(f"{url}/check", headers=env.as_(env.lina))
    assert (r.json()["checked"], r.json()["drifted"]) == (False, False)


# ── 取数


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
    # 120 格 × 2 条线；时间写的是一格的开始
    assert len(rows) == 240
    assert rows[:2] == [
        ["2026-12-09 09:00:00", "agent", 0.9],
        ["2026-12-09 09:00:00", "report", 0.4],
    ]
    assert rows[-1][0] == "2026-12-09 09:59:30"


async def test_gap_stays_empty(env: Env, prom: FakePrometheus) -> None:
    """停了十分钟的那一段是空的，线在那里断开。"""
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
    # 按名字排：刷新时顺序不变，颜色也就不变
    assert [r[1] for r in out["result"]["rows"][:3]] == ["s6", "s7", "s8"]
    assert out["result"]["truncated"] is False


async def test_lines_are_not_cut_by_the_chart_limit(env: Env, prom: FakePrometheus) -> None:
    """一格多宽按看多久自动定，做图的人算不出有几行：图上设的行数不管按时间画的，只有平台的上限管。"""
    prom.lines = [({"service": f"s{i:02}"}, const(i)) for i in range(50)]
    ds = await add_dataset(env, prom)
    by_time = [{"field": "__time__"}, {"field": "service"}]
    out = (await run(env, ds, dims=by_time, limit=300, top=5))["result"]
    assert (len(out["rows"]), out["truncated"]) == (5 * 120, False)
    # 线太多：整条整条地截，不会剩半条，留下的是高的
    out = (await run(env, ds, dims=by_time))["result"]
    assert (len(out["rows"]), out["truncated"], out["limit"]) == (5000 // 120 * 120, True, 5000)
    assert out["rows"][0][1] == "s09"
    # 不按时间画的照旧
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
    ds = await add_dataset(env, prom)
    body = {
        "name": "用量",
        "data_type": "bytes",
        "expr": "used  # 注释",
        "rollup": "sum",
        "version": ds["version"],
    }
    r = await env.http.post(
        f"/v1/datasets/{ds['dataset_uuid']}/metrics", json=body, headers=env.as_(env.lina)
    )
    ds = r.json()
    prom.asked.clear()
    prom.lines = [
        ({"service": "a", "__metric__": "0"}, const(0.5)),
        ({"service": "a", "__metric__": "1"}, const(2048)),
        ({"service": "b", "__metric__": "1"}, const(1024)),
    ]
    out = await run(env, ds, dims=[{"field": "service"}])
    assert out["result"]["rows"] == [["a", 0.5, 2048], ["b", None, 1024]]
    (asked,) = prom.asked
    # 注释后面换了行，不会把后面的括号也注释掉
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
    # 一个数的图照样给一行，显示成「—」
    assert (await run(env, ds))["result"]["rows"] == [[None]]


async def test_failures_say_why(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    # 逐个：四种失败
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
    # 从表建的数据集不支持「只看最高的几条」
    sales = await env.add_dataset((await env.add_dw())["conn_uuid"], visibility="public")
    out = await run(env, sales, top=3)
    assert out["failure"]["code"] == "BAD_QUERY"


async def test_values_preview_and_trial(env: Env, prom: FakePrometheus) -> None:
    ds = await add_dataset(env, prom)
    headers, uid = env.as_(env.lina), ds["dataset_uuid"]
    r = await env.http.post(
        "/v1/query/values", json={"dataset": uid, "field": "service"}, headers=headers
    )
    assert r.json()["values"] == ["agent", "report"]
    assert "[1d:30m]" in prom.asked[-1].promql

    r = await env.http.post("/v1/query/preview", json={"dataset": uid}, headers=headers)
    assert [c["key"] for c in r.json()["columns"]] == ["pod", "service", "内存使用率"]
    assert r.json()["rows"] == [["agent-1", "agent", 0.9], ["report-1", "report", 0.4]]

    trial = {"dataset": uid, "expr": "up", "rollup": "avg", "by": "service"}
    r = await env.http.post("/v1/query/trial", json=trial, headers=headers)
    assert (r.json()["suggested_type"], r.json()["groups"][0]) == ("percent", ["agent", 0.9])
    assert "avg by (service)" in prom.asked[-1].promql
    prom.error = (400, "bad_data", "1:1: parse error")
    r = await env.http.post("/v1/query/trial", json=trial, headers=headers)
    assert (r.json()["ok"], r.json()["error"]) == (False, "指标算不出来：1:1: parse error")


# ── 看板上的时间筛选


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
    # 自己选的：到分钟，按平台时区，含「止」那一分钟
    out = await ask(line, {"from": "2026-12-09T08:00", "to": "2026-12-09T08:29"})
    rows = out["result"]["rows"]
    assert (rows[0][0], rows[-1][0]) == ("2026-12-09 08:00:00", "2026-12-09 08:29:30")
    # 还没到的时间：说清楚，不去查
    out = await ask(line, {"from": "2026-12-10T08:00", "to": "2026-12-10T09:00"})
    assert out["failure"]["code"] == "BAD_QUERY"
    # 和上一段比：同一个数，往前一天的那一刻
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
    """一格一天从本地零点开始，不是从 UTC 零点。"""
    now = datetime(2026, 12, 9, 10, 7, 13, tzinfo=SH)
    texts = Grid.over(now - timedelta(days=200), now).texts(now)
    assert texts[0] == "2026-05-23 00:00"
    assert texts[-1] == "2026-12-09 00:00"
    # 最后一格是还没走完的那一格
    texts = Grid.over(now - timedelta(days=1), now).texts(now)
    assert (texts[0], texts[-1]) == ("2026-12-08 10:05", "2026-12-09 10:05")
