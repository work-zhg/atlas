from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from atlas_itest.company import TENANTS, Company, all_but, sign_in
from atlas_itest.kit import until
from atlas_itest.load import Server, Stats, lane, meanwhile, press
from conftest import BASIC, BOSS, Desk

COUNT, OPEN_S, CLOSE_S = 10, 180, 600
HOME = (
    "/uc/api/v1/auth/me",
    "/atlas/v1/me",
    "/atlas/v1/agents?limit=100",
    "/atlas/v1/threads?limit=30",
)
STEPS = (
    "SELECT kind, status, count(*) AS n,"
    " round(max(extract(epoch FROM finished_at - created_at))) AS s FROM ops_tenant_operation"
    " WHERE tenant_uuid = ANY(%(t)s::uuid[]) GROUP BY 1, 2 ORDER BY 1"
)


@pytest.mark.case("TNT-L01")
def test_tnt_l01(
    desk: Desk, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    other = Company.load(desk.config.company_file("agent"))
    member = sign_in(desk.config, other, "甲成员一")

    calls = [{"name": "接口", "path": path} for path in HOME]

    def home(tier: str) -> Callable[[], list[dict[str, Any]]]:
        more = {"parallel": len(HOME), "whole": "首页", "seconds": 28, "every_s": 5}
        return lambda: [lane(tier, [member], [calls], **more)]

    press(cluster, stats, *home("平时")())
    over = threading.Event()

    links: list[int] = []

    def counting() -> None:
        while not over.wait(10):
            links.append(int(cluster.psql("atlas", "SELECT count(*) FROM pg_stat_activity")))

    watching = threading.Thread(target=counting)
    watching.start()
    began = time.time()
    codes = [desk.code() for _ in range(COUNT)]
    blocked = all_but(desk.api, BASIC)

    def start(code: str) -> Company:
        body = {
            "code": code,
            "name": f"一起开的{code}",
            "blocked_apps": blocked,
            "admin": {"account": "admin", "name": BOSS, "email": "admin@example.com"},
        }
        with stats.timed("提交开通"):
            made = desk.api.post(TENANTS, body)
        return desk.keep(made["tenant"], made["temp_password"])

    def finished(company: Company, since: float) -> float:
        desk.settled(company)
        return round(time.time() - since)

    try:
        with (
            meanwhile(cluster, stats, member, home("同时开")),
            ThreadPoolExecutor(COUNT) as pool,
        ):
            companies = list(pool.map(start, codes))
            took = sorted(pool.map(lambda c: finished(c, began), companies))
        ids = [c.id for c in companies]
        opened = desk.rows("atlas_opscenter", STEPS, t=ids)
        opening = {
            "用户中心": server.peak("atlas-usercenter", began),
            "运营中心": server.peak("atlas-opscenter", began),
            "Agent 服务": server.peak("atlas-server", began),
            "技能": server.peak("atlas-skill", began),
            "数据库": server.peak("postgres-0", began),
            **server.summary(began),
        }
        Api(desk.config.base_url, codes[0], "admin", companies[0].people[BOSS].password).close()
        shut = time.time()

        def close(company: Company) -> float:
            path = f"{TENANTS}/{company.id}"
            desk.api.post(f"{path}/suspend", {"reason": "集成测试跑完了"})
            desk.settled(company)
            desk.api.post(f"{path}/close", {"confirm_code": company.code})
            until(lambda: gone(company), CLOSE_S + 300, 3)
            return round(time.time() - shut)

        def gone(company: Company) -> bool:
            done = desk.kinds(company, "CLOSE")
            return bool(done) and done[-1]["status"] != "RUNNING"

        with (
            meanwhile(cluster, stats, member, home("同时关")),
            ThreadPoolExecutor(COUNT) as pool,
        ):
            closed = sorted(pool.map(close, companies))
    finally:
        over.set()
        watching.join()
    every = desk.rows("atlas_opscenter", STEPS, t=ids)
    kept(
        {
            "用时": stats.lines(),
            "开通完成的秒数": took,
            "开通": opened,
            "关闭完成的秒数": closed,
            "全部操作": every,
            "数据库连接最多": max(links, default=0),
            "开的时候": opening,
            "关的时候": server.summary(shut),
        }
    )
    assert {(e["kind"], e["status"], e["n"]) for e in every} == {
        ("OPEN", "DONE", COUNT),
        ("SUSPEND", "DONE", COUNT),
        ("CLOSE", "DONE", COUNT),
    }
    assert stats.failed() == {}
    assert (took[-1] <= OPEN_S, closed[-1] <= CLOSE_S) == (True, True)
    usual = stats.at("平时 首页", 50)
    slow = {t: stats.at(f"{t} 首页", 50) / usual for t in ("同时开", "同时关")}
    assert {t: round(s, 1) for t, s in slow.items() if s > 2} == {}
