from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, row, row_action
from atlas_itest.cluster import Cluster
from atlas_itest.db import Database
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import DATABASE, SPACE
from playwright.sync_api import Page, expect

Ui = Callable[[str], Page]
Watch = Callable[..., PageProblems]
NAME, SERVICE = "容器反复重启", "itest-crash"
DOWN_S, SEEN_S, OVER_S = 600, 900, 1800
CRASHING = f"""
apiVersion: v1
kind: Pod
metadata: {{name: {SERVICE}, namespace: {SPACE}, labels: {{app: {SERVICE}}}}}
spec:
  terminationGracePeriodSeconds: 0
  containers:
    - name: {SERVICE}
      image: registry.k8s.io/pause:3.10.2
      imagePullPolicy: IfNotPresent
      command: [/itest-no-such-program]
      resources: {{requests: {{cpu: 1m, memory: 4Mi}}, limits: {{memory: 16Mi}}}}
"""


@pytest.mark.case("SYS-P02")
def test_sys_p02(cluster: Cluster, db: Database, ui: Ui, watch: Watch, screens: Screens) -> None:
    (now,) = db.rows(DATABASE, "SELECT now() AS at")

    def alerts() -> list[dict[str, Any]]:
        return db.rows(
            DATABASE,
            "SELECT kind, started_at, ended_at, summary FROM mon_alert"
            " WHERE name = %(n)s AND labels ->> 'service' = %(s)s AND created_at >= %(t)s",
            n=NAME,
            s=SERVICE,
            t=now["at"],
        )

    unlike = []
    try:
        with cluster.stopped("atlas-monitoring"):
            cluster.kubectl("apply -f -", CRASHING)
            time.sleep(DOWN_S)
            assert alerts() == []
        back = time.monotonic()
        until(lambda: bool(alerts()), SEEN_S, 5)
        print(f"监控告警恢复 {time.monotonic() - back:.0f} 秒后补上了这条", alerts())
        page = ui("/alerts")
        watch(page)
        line = row(page, SERVICE)
        for text in (NAME, "系统告警"):
            if text not in line.inner_text():
                unlike.append(f"列表里没有写「{text}」")
        screens.take(page, "告警列表里补上了")
        row_action(page, line, "日志")
        page.wait_for_url(re.compile("/logquery-ops-ui/"))
        quiet(page)
        expect(page.locator("main")).to_contain_text(SERVICE)
        screens.take(page, "日志查询已经选好")
    finally:
        cluster.kubectl(f"-n {SPACE} delete pod {SERVICE} --ignore-not-found")
    gone = time.monotonic()
    until(lambda: alerts()[-1]["ended_at"] is not None, OVER_S, 10)
    print(f"删掉以后 {(time.monotonic() - gone) / 60:.0f} 分钟变成已恢复")
    page = ui("/alerts?state=ended")
    screens.take(page, "已恢复")
    kept = alerts()
    assert [(a["kind"], a["ended_at"] is not None) for a in kept] == [("base", True)]
    assert unlike == []
