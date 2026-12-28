from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import pytest
from atlas_itest.api import ApiError
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.load import Server, Stats, lane, press
from conftest import LOGS, Logs

PEOPLE, EVERY_S, LAST_S = 10, 10, 300
WORDS = ("timeout", "error", "失败", "retry", "connect", "POST", "uvicorn", "redis", "模型", "run")
REFUSED, LIMIT_S, FRESH_S = "422", 10, 60


@pytest.mark.case("SRH-L01")
def test_srh_l01(
    logs: Logs, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    now = datetime.now(UTC)
    week = {"start": (now - timedelta(days=7)).isoformat(), "end": now.isoformat()}
    rounds = [
        [{"name": "查 7 天", "path": f"{LOGS}/search?{urlencode(week | {'text': word})}"}]
        for word in WORDS
    ]
    press(cluster, stats, lane("1 个人", [logs.api], rounds, count=len(rounds)))
    began = time.time()
    given = lane(
        "10 个人",
        [logs.api],
        rounds,
        workers=PEOPLE,
        seconds=LAST_S,
        arrive_s=EVERY_S,
        every_s=EVERY_S,
    )
    pressed: dict[str, Any] = {}
    pressing = threading.Thread(target=lambda: pressed.update(press(cluster, stats, given)))
    pressing.start()
    fresh, lost = [], []
    while pressing.is_alive():
        status, trace = logs.api.traced("/atlas/v1/me")
        assert status == 200
        since = time.monotonic()

        def here(trace: str = trace) -> bool:
            try:
                return bool(logs.search(last_min=10, request_id=trace)["data"])
            except ApiError as error:
                lost.append(error.status)
                return False

        until(here, 180, 2)
        fresh.append(round(time.monotonic() - since))
        time.sleep(15)
    kept(
        {
            "用时": stats.lines(),
            "新日志几秒后查得到": sorted(fresh),
            "查新日志没成": lost,
            "日志库": server.peak("atlas-victorialogs", began),
            "日志查询服务": server.peak("atlas-logquery", began),
            **server.summary(began),
            **pressed,
        }
    )
    assert not {code for code in stats.failed() if code != REFUSED}
    assert all("请缩小时间范围" in said for said in pressed["报错的说法"])
    assert stats.at("10 个人 查 7 天") <= LIMIT_S
    assert lost == []
    assert max(fresh) <= FRESH_S
