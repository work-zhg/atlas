from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from atlas_itest.company import Company, sign_in
from atlas_itest.kit import until
from atlas_itest.load import Server, Stats, lane, press
from conftest import ATLAS, MEMBER, PLAIN, Lab
from preset import TOPICS, fill, first_words, quota, roomy

PRESS = Path(__file__).with_name("streams_press.py")
SAY = "只回复两个字：收到"
FIRST, ALL, HOLD_S, SETTLE_S = 300, 650, 600, 60
TURNS, EVENTS = 250, 10_000
SLOW = (
    "SELECT count(*) FROM pg_stat_activity WHERE datname = 'atlas' AND state = 'active'"
    " AND backend_type = 'client backend' AND now() - query_start > interval '1 second'"
    " AND query NOT LIKE '%pg_stat_activity%'"
)


def heavy_user(lab: Lab, cluster: Cluster, threads: int, turns: int = 0) -> tuple[str, str]:
    who = lab.person("老用户", {"atlas": "ATLAS_MEMBER"})
    thread = lab.chatted(who, lab.agent("聊天", PLAIN, readers=(who,)), SAY)
    fill(cluster, thread, threads - 1, turns, EVENTS if turns else 0)
    return who, thread


@pytest.mark.case("RUN-L04")
def test_run_l04(
    lab: Lab, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    who, long = heavy_user(lab, cluster, 1000, TURNS)
    (size,) = lab.rows(
        "SELECT (SELECT count(*) FROM thread WHERE created_by_uuid = %(u)s) AS threads,"
        " (SELECT count(*) FROM message WHERE thread_uuid = %(t)s) AS messages,"
        " (SELECT count(*) FROM run_event WHERE thread_uuid = %(t)s) AS events",
        u=lab[who].id,
        t=long,
    )
    assert size["threads"] == 1000 and size["messages"] >= 500 and size["events"] >= EVENTS
    api = lab.api(who)
    path, thread = f"{ATLAS}/threads", f"{ATLAS}/threads/{long}"
    cursors = []
    for _ in range(12):
        page = api.get(path, limit=30, **({"cursor": cursors[-1]} if cursors else {}))
        cursors.append(page["next_cursor"])

    def get(name: str, where: str, **more: Any) -> dict[str, Any]:
        query = {k: v for k, v in more.items() if k not in ("events", "expect")}
        rest = {k: more[k] for k in ("events", "expect") if k in more}
        return {"name": name, "path": f"{where}?{urlencode(query)}" if query else where} | rest

    looks = [
        [
            get("列表", path, limit=30),
            get("翻页", path, limit=30, cursor=cursors[n % 12]),
            get("翻页", path, limit=30, cursor=cursors[(n + 1) % 12]),
            get("搜索", path, limit=30, q=TOPICS[n % 10], expect=TOPICS[n % 10]),
            get("搜不到", path, limit=30, q=f"没有这句话{n}", expect='"data":[]'),
        ]
        for n in range(200)
    ]
    opens = [
        [
            get("取会话", thread),
            get("取消息", f"{thread}/messages", limit=50),
            get("取事件", f"{thread}/events", events=500),
        ]
    ]

    def lanes(tier: str, workers: int, seconds: int) -> list[dict[str, Any]]:
        more = {"seconds": seconds, "pause": [0.2, 1]}
        return [
            lane(tier, [api], looks, workers=workers, **more),
            lane(tier, [api], opens, workers=workers, parallel=3, whole="打开长对话", **more),
        ]

    press(cluster, stats, *lanes("1 个人", 1, 20))
    began, slow = time.time(), []
    going = threading.Event()

    def sample() -> None:
        while not going.wait(2):
            slow.append(int(cluster.psql("atlas", SLOW)))

    watching = threading.Thread(target=sample)
    watching.start()
    pressed = press(cluster, stats, *lanes("10 个人", 5, 180))
    going.set()
    watching.join()
    kept(
        {
            "数据": size,
            "用时": stats.lines(),
            "看到超过 1 秒的查询": f"{sum(1 for s in slow if s)} / {len(slow)} 次抽样",
            "Agent 服务": server.peak("atlas-server", began),
            "数据库": server.peak("postgres-0", began),
            **server.summary(began),
            **pressed,
        }
    )
    assert stats.failed() == {}
    limits = {"列表": 0.5, "翻页": 0.5, "搜索": 1, "搜不到": 1, "打开长对话": 1.5}
    over = {
        f"10 个人 {what}": round(stats.at(f"10 个人 {what}"), 2)
        for what, limit in limits.items()
        if stats.at(f"10 个人 {what}") > limit
    }
    assert (over, sum(slow)) == ({}, 0)


@pytest.mark.case("RUN-L03")
def test_run_l03(lab: Lab, cluster: Cluster, server: Server, kept: Callable[[Any], None]) -> None:
    who, _ = heavy_user(lab, cluster, ALL)
    threads = lab.rows(
        "SELECT thread_uuid::text AS t FROM thread WHERE created_by_uuid = %(u)s", u=lab[who].id
    )
    agent = lab.agent("只回一句")

    def talk(times: int) -> list[float]:
        took = []
        for _ in range(times):
            run = lab.ask(MEMBER, lab.thread(MEMBER, agent), SAY)
            assert lab.finished(MEMBER, run)["status"] == "succeeded"
            took.append(round(first_words(lab, run), 2))
        return sorted(took)

    def used() -> dict[str, int]:
        return {
            "内存 MB": server.samples[-1].pods[
                next(p for p in server.samples[-1].pods if p.startswith("atlas-server-"))
            ][1],
            "Redis 连接": cluster.redis_links(),
        }

    quiet_talk, before, began = talk(5), used(), time.time()
    watcher = sign_in(lab.config, lab.company, who)
    given = {
        "host": httpx.URL(lab.config.base_url).host,
        "cookie": watcher.head["Cookie"],
        "paths": [f"{ATLAS}/threads/{t['t']}/events" for t in threads],
        "first": FIRST,
        "all": ALL,
        "hold_s": HOLD_S,
    }
    result = cluster.pressing(PRESS.read_text(), json.dumps(given))
    time.sleep(60)
    during, busy_talk = used(), talk(5)
    lines = [json.loads(line) for line in result().splitlines()]
    found = {k: v for line in lines for k, v in line.items() if k != "at"}
    time.sleep(SETTLE_S)
    after = used()
    kept(
        {
            "长连接": found,
            "首字，没有压力": quiet_talk,
            "首字，300 个连接时": busy_talk,
            "之前": before,
            "300 个连接时": during,
            "断开 1 分钟后": after,
            "Agent 服务": server.peak("atlas-server", began),
            **server.summary(began),
        }
    )
    assert found["开第一批"]["结果"] == {"200": FIRST}
    assert found["保持以后"]["断开的"] == {}
    extra = found["开到上限以上"]
    assert set(extra["结果"]) == {"200", "503"} and "STREAMS_BUSY" in str(extra["被拒绝的说法"])
    assert (found["第一批受影响的"], found["断开后马上重连"]["结果"]) == ({}, {"200": FIRST})
    assert busy_talk[2] <= 1.5 * quiet_talk[2]
    assert after["Redis 连接"] <= before["Redis 连接"] + 10
    assert after["内存 MB"] <= before["内存 MB"] * 1.2


@pytest.mark.case("RUN-L02")
def test_run_l02(
    lab: Lab, ops: Api, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    running, count = 5, 20
    other = Company.load(lab.config.company_file("flow"))
    theirs = sign_in(lab.config, other, "甲管理员")
    general = next(a for a in theirs.get(f"{ATLAS}/agents")["data"] if a["name"] == "通用助手")
    agent = lab.agent("只回一句")
    threads = [lab.thread(MEMBER, agent) for _ in range(count)]
    seen: list[int] = []
    going = threading.Event()

    def sample() -> None:
        while not going.wait(0.3):
            (row,) = lab.rows(
                "SELECT count(*) AS n FROM run WHERE tenant_uuid = %(t)s AND status = 'running'",
                t=lab.company.id,
            )
            seen.append(row["n"])

    def outsider() -> dict[str, float]:
        thread = theirs.post(f"{ATLAS}/threads", {"agent_id": general["id"]})["id"]
        body = {"content": [{"type": "text", "text": SAY}], "approval_mode": None}
        run = theirs.post(f"{ATLAS}/threads/{thread}/runs", body)["run_id"]
        ends = ("succeeded", "failed", "cancelled")
        until(lambda: theirs.get(f"{ATLAS}/runs/{run}")["status"] in ends, 300, 1)
        assert theirs.get(f"{ATLAS}/runs/{run}")["status"] == "succeeded"
        return {"等着开始": waited(lab, [run])[0], "首字": round(first_words(lab, run), 1)}

    with roomy(ops, lab), quota(ops, lab, running):
        calm = [outsider() for _ in range(2)]
        watching = threading.Thread(target=sample)
        watching.start()
        with ThreadPoolExecutor(count) as pool:
            runs = list(pool.map(lambda t: lab.ask(MEMBER, t, SAY), threads))
            time.sleep(2)
            guests = [outsider() for _ in range(3)]
            done = list(pool.map(lambda r: lab.finished(MEMBER, r, 600), runs))
        going.set()
        watching.join()
    queues = waited(lab, runs)
    states = [d["status"] for d in done]
    left = lab.rows(
        "SELECT count(*) AS n FROM run WHERE run_uuid = ANY(%(r)s::uuid[])"
        " AND (status <> 'succeeded' OR queued_at IS NOT NULL)",
        r=runs,
    )
    kept(
        {
            "规模": f"配额 {running}，同时发 {count} 轮（模型同时只能写一个，按比例缩小）",
            "同时在跑最多": max(seen),
            "状态": sorted(set(states)),
            "排队秒数": queues,
            "别的企业，平时": calm,
            "别的企业，这时": guests,
            **server.summary(),
        }
    )
    assert states == ["succeeded"] * count
    assert left == [{"n": 0}]
    assert max(seen) <= running
    assert queues[-1] <= 90
    assert max(g["等着开始"] for g in guests) <= 2


def waited(lab: Lab, runs: list[str]) -> list[float]:
    rows = lab.rows(
        "SELECT extract(epoch FROM started_at - created_at) AS s FROM run"
        " WHERE run_uuid = ANY(%(r)s::uuid[]) ORDER BY 1",
        r=runs,
    )
    return [round(float(r["s"]), 1) for r in rows]
