from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.company import Person
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.load import Server, Stats, crowd, lane, press
from conftest import ADMIN

HOME = (
    "/uc/api/v1/auth/me",
    "/atlas/v1/me",
    "/atlas/v1/agents?limit=100",
    "/atlas/v1/agents/default",
    "/atlas/v1/threads?limit=30",
    "/knowledge/v1/knowledge-sets",
    "/atlas/v1/skills",
)
TIERS = (("60 人 60 秒", 60, 60), ("60 人 5 秒", 60, 5), ("100 人 5 秒", 100, 5))
LIMITS = {"60 人 60 秒": (1.5, 2.5), "60 人 5 秒": (5, 5)}


@pytest.mark.case("ENV-L01")
def test_env_l01(
    config: Config,
    db: Database,
    cluster: Cluster,
    server: Server,
    stats: Stats,
    kept: Callable[[Any], None],
) -> None:
    label = os.environ.get("ITEST_COMPANY", "agent")
    company, people = crowd(config, label, ADMIN, 100, {"atlas": "ATLAS_MEMBER"})
    peaks: dict[str, Any] = {}
    logins = 0
    (now,) = db.rows("atlas_usercenter", "SELECT now() AS at")

    def arrive(person: Person) -> list[dict[str, Any]]:
        body = {"tenant": company.code, "account": person.account, "password": person.password}
        path = "/uc/api/v1/auth/login"
        login = {"name": "登录", "method": "POST", "path": path, "body": body, "signs": True}
        return [login, *({"name": "首页接口", "path": path} for path in HOME)]

    for tier, count, within in TIERS:
        began = time.time()
        logins += count
        rounds = [arrive(p) for p in people[:count]]
        more = {"workers": count, "arrive_s": within, "parallel": len(HOME), "whole": "首页全部"}
        pressed = press(cluster, stats, lane(tier, [], rounds, **more), stubborn=True)
        time.sleep(15)
        peaks[tier] = {
            "用户中心": server.peak("atlas-usercenter", began),
            "Agent 服务": server.peak("atlas-server", began),
            **server.summary(began),
            **pressed,
        }
        if not server.fine:
            break
    ids = [p.id for p in people]
    logged = db.rows(
        "atlas_usercenter",
        "SELECT ok, count(*) AS n FROM uc_login_log"
        " WHERE user_uuid = ANY(%(p)s::uuid[]) AND occurred_at >= %(t)s GROUP BY 1",
        p=ids,
        t=now["at"],
    )
    kept({"用时": stats.lines(), "服务器": peaks, "登录记录": logged})
    assert logged == [{"ok": True, "n": logins}]
    over = {}
    for tier, (login, home) in LIMITS.items():
        for name, limit in ((f"{tier} 登录", login), (f"{tier} 首页接口", home)):
            if stats.failed(name) or stats.at(name) > limit:
                over[name] = (round(stats.at(name), 2), limit, stats.failed(name))
    assert over == {}
