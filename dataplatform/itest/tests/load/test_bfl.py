from __future__ import annotations

import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.load import Server, Stats, lane, meanwhile, press
from conftest import PROXY, REPORT, Pipe, yesterday

BOARD = "模型用量"
DAYS, PEOPLE, EVERY_S, LIMIT_S = 30, 10, 30, 5400
AT_ONCE = 4


@pytest.mark.case("BFL-L01")
def test_bfl_l01(
    pipe: Pipe,
    cluster: Cluster,
    server: Server,
    stats: Stats,
    case_id: str,
    kept: Callable[[Any], None],
) -> None:
    api = pipe.ops
    boards = api.get(f"{REPORT}/dashboards")["items"]
    board = next(b["dashboard_uuid"] for b in boards if b["name"] == BOARD)
    charts = api.get(f"{REPORT}/dashboards/{board}")["charts"]
    draws = [
        {
            "name": "一张图",
            "method": "POST",
            "path": f"{REPORT}/query",
            "body": {"dashboard": board, "chart": chart["chart_uuid"], "filters": {}},
            "expect": '"ok":true',
        }
        for chart in charts
    ]
    model = [{"name": "模型平台接口", "path": "/model/api/v1/keys/me"}]

    def people(tier: str) -> list[dict[str, Any]]:
        more = {"workers": PEOPLE, "seconds": 55, "arrive_s": EVERY_S, "every_s": EVERY_S}
        return [
            lane(tier, [api], [draws], parallel=6, whole="看板", **more),
            lane(tier, [api], [model], seconds=55, every_s=2),
        ]

    press(cluster, stats, *people("平时"))
    before = pipe.reported()
    reason = f"集成测试 {case_id} {time.strftime('%m%d%H%M%S')}"
    last = yesterday()
    tasks = [t["code"] for t in pipe.rows("SELECT code FROM dp_task WHERE enabled")]
    began = time.time()
    made = api.post(
        f"{PROXY}/backfills",
        {
            "tasks": tasks,
            "date_from": f"{last - timedelta(days=DAYS - 1)}",
            "date_to": f"{last}",
            "with_downstream": True,
            "reason": reason,
        },
    )["backfill_uuid"]
    pods: list[int] = []
    running: list[int] = []

    def status() -> str:
        (row,) = pipe.rows("SELECT status FROM dp_backfill WHERE backfill_uuid = %(b)s", b=made)
        return row["status"]

    def ended() -> bool:
        (now,) = pipe.rows(
            "SELECT count(*) AS n FROM dp_run r JOIN dp_batch b USING (batch_uuid)"
            " WHERE b.backfill_uuid = %(b)s AND r.status = 'running'",
            b=made,
        )
        running.append(now["n"])
        pods.append(len(pipe.pods()))
        return status() != "running" or not server.fine

    try:
        with meanwhile(cluster, stats, api, lambda: people("补数时")):
            took = until(ended, LIMIT_S, 5)
    finally:
        if status() == "running":
            api.post(f"{PROXY}/backfills/{made}/cancel")
    batches = pipe.rows(
        "SELECT status, count(*) AS n, round(avg(extract(epoch FROM updated_at - created_at))) AS s"
        " FROM dp_batch WHERE backfill_uuid = %(b)s GROUP BY 1",
        b=made,
    )
    kept(
        {
            "用时": stats.lines(),
            "补完用了几秒": round(took),
            "每天": batches,
            "同时在跑的任务最多": max(running),
            "同步 Pod 最多": max(pods),
            "分析库": server.peak("atlas-starrocks", began),
            "业务库": server.peak("postgres-0", began),
            **server.summary(began),
        }
    )
    assert stats.failed() == {}
    assert [(b["status"], b["n"]) for b in batches] == [("done", DAYS)]
    assert pipe.reported() == before
    assert max(running) <= AT_ONCE
    slower = {
        what: round(stats.at(f"补数时 {what}") / stats.at(f"平时 {what}"), 2)
        for what in ("看板", "模型平台接口")
    }
    assert slower["看板"] <= 2 and slower["模型平台接口"] <= 1.2, slower
