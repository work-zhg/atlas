from __future__ import annotations

import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from atlas_itest.config import Config
from atlas_itest.load import Server, Stats, crowd, lane, press
from conftest import ADMIN, API, MANAGER, Lab, time_filter
from warehouse import Warehouse

TABLE = "half_orders"
DIMS = (("region",), ("category",), ("customer",), ("order_date",), ("region", "category"))
LIMIT_S, AT_ONCE, SETTLE_S = 5, 8, 40


@pytest.mark.case("DSH-L01")
def test_dsh_l01(
    lab: Lab,
    config: Config,
    warehouse: Warehouse,
    cluster: Cluster,
    server: Server,
    stats: Stats,
    kept: Callable[[Any], None],
) -> None:
    label = os.environ.get("ITEST_COMPANY", "jia")
    company, people = crowd(config, label, ADMIN, 50, {})
    boss = lab.person("甲报表管理员", MANAGER)
    conn = lab.connect(boss, "慢一秒的库", warehouse.passwords["reader"])
    data = lab.dataset(
        boss, "慢一秒的订单", table=TABLE, conn=conn["conn_uuid"], time_field="order_date"
    )
    data = lab.metric(boss, data, "金额合计", "SUM(amount)", "decimal")
    charts = [
        lab.chart(data, f"{'和'.join(dim)} {metric}", "Table", dim, metric)
        for dim in DIMS
        for metric in ("表数", "金额合计")
    ]
    made = lab.board(boss, "十张图", charts, [time_filter()])
    board, pick = made["dashboard_uuid"], made["filters"][0]["filter_uuid"]
    charts = made["charts"]
    with ThreadPoolExecutor(4) as pool:
        apis = list(
            pool.map(lambda p: Api(config.base_url, company.code, p.account, p.password), people)
        )

    def opened(chosen: dict[str, Any]) -> list[dict[str, Any]]:
        def draw(chart: dict[str, Any]) -> dict[str, Any]:
            body = {"dashboard": board, "chart": chart["chart_uuid"], "filters": chosen}
            ask = {"name": "一张图", "method": "POST", "path": f"{API}/query", "body": body}
            return ask | {"expect": '"ok":true'}

        first = {"name": "看板", "path": f"{API}/dashboards/{board}"}
        return [first, *(draw(c) for c in charts)]

    def day(number: int) -> dict[str, Any]:
        point = f"{date.today() - timedelta(days=number + 2)}"
        return {pick: {"from": point, "to": point}}

    tiers = {
        "20 人一样": [{pick: "l30"}] * 20,
        "20 人各选一天": [day(n) for n in range(20)],
        "50 人一样": [{pick: "l7"}] * 50,
    }
    found: dict[str, Any] = {}
    for tier, chosen in tiers.items():
        began = time.time()
        before = asked(warehouse)
        rounds = [opened(c) for c in chosen]
        given = lane(tier, apis[: len(chosen)], rounds, arrive_s=0.5, parallel=6, whole="全部图")
        with warehouse.sampling(TABLE, 45) as seen:
            pressed = press(cluster, stats, given)
        found[tier] = {
            "到数据库的查询": asked(warehouse) - before,
            "同时在跑最多": max(seen.seen, default=0),
            "报表服务": server.peak("atlas-report", began),
            **server.summary(began),
            **pressed,
        }
        time.sleep(SETTLE_S)
    for api in apis:
        api.close()
    kept({"用时": stats.lines(), "每一档": found})
    failed = {tier: f for tier in tiers if (f := stats.failed(f"{tier} 看板", f"{tier} 一张图"))}
    assert failed == {}
    wrong = {}
    for tier in ("20 人一样", "50 人一样"):
        if found[tier]["到数据库的查询"] > len(charts):
            wrong[f"{tier} 的查询数"] = found[tier]["到数据库的查询"]
    if stats.at("20 人一样 全部图") > LIMIT_S:
        wrong["20 人一样 95%"] = stats.at("20 人一样 全部图")
    most = max(f["同时在跑最多"] for f in found.values())
    if most > AT_ONCE:
        wrong["同时在跑"] = most
    assert wrong == {}


def asked(warehouse: Warehouse) -> int:
    return int(
        warehouse.number(
            "SELECT coalesce(sum(calls), 0) FROM pg_stat_statements s"
            f" JOIN pg_roles r ON r.oid = s.userid WHERE r.rolname = 'reader'"
            f" AND s.query LIKE '%{TABLE}%GROUP BY%'"
        )
    )
