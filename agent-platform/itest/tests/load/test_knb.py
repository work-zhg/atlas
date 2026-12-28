from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.load import Server, Stats, lane, meanwhile, press
from conftest import BUILDER, MEMBER, Lab
from preset import first_words

KB, KB_DB = "/knowledge/v1", "atlas_knowledge"
FORM = {"doc_form": "hierarchical_model", "process_rule": '{"mode": "hierarchical"}'}
TOPICS = ("考勤", "休假", "报销", "采购", "差旅", "培训", "招聘", "合同", "资产", "保密")
PLACES = ("北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "西安", "南京", "苏州")
READY_S, BUSY_S = 1200, 60
ONE, WHOLE = "只查 1 个库", "查整个知识集"
NEEDED = {ONE: (10, 1.0, 25), WHOLE: (5, 1.5, 9)}


def article(number: int, sections: int) -> str:
    dice = random.Random(number)
    parts = [f"# 第 {number} 号规定"]
    for n in range(sections):
        topic, place = dice.choice(TOPICS), dice.choice(PLACES)
        days, money = dice.randint(1, 60), dice.randint(100, 9000)
        parts.append(
            f"## {n + 1}. {place}{topic}（编号 {number}-{n}）\n\n"
            f"{place}的{topic}事项由第 {dice.randint(1, 40)} 组负责，要在 {days} 天以内办完，"
            f"单笔金额不超过 {money} 元。超过的先写明原因，再交给部门负责人确认。"
            f"材料不全的退回一次，第二次还不全的本季度不再受理。"
        )
    return "\n\n".join(parts)


class Shelves:
    def __init__(self, lab: Lab) -> None:
        self.lab, self.api = lab, lab.api(BUILDER)

    def set(self, what: str) -> dict[str, Any]:
        body = {"name": self.lab.named(what)[:40], "description": "压测用的规定"}
        return self.api.post(f"{KB}/knowledge-sets", body)

    def base(self, what: str, set_id: str) -> str:
        body = {
            "name": self.lab.named(what),
            "description": what,
            "set_id": set_id,
            "visibility": "private",
            "doc_form": "hierarchical_model",
        }
        return self.api.post(f"{KB}/datasets", body)["id"]

    def upload(self, base: str, numbers: range, sections: int) -> list[str]:
        files = [("files", (f"规定{n}.md", article(n, sections).encode())) for n in numbers]
        path = f"{KB}/datasets/{base}/documents"
        found = self.api.call("POST", path, files=files, data=FORM)
        return [d["id"] for d in found["documents"]]

    def states(self, docs: list[str]) -> dict[str, int]:
        rows = self.lab.rows(
            "SELECT indexing_status AS s, count(*) AS n FROM kb_document"
            " WHERE uuid::text = ANY(%(d)s) GROUP BY 1",
            KB_DB,
            d=docs,
        )
        return {r["s"]: r["n"] for r in rows}

    def done(self, docs: list[str]) -> bool:
        now = self.states(docs)
        assert not now.get("error"), now
        return now.get("completed", 0) == len(docs)


def asked(number: int) -> str:
    dice = random.Random(number * 7919)
    topic, place = dice.choice(TOPICS), dice.choice(PLACES)
    return (
        f"{place}的{topic}要在几天以内办完，第 {dice.randint(0, 399)} 号规定是怎么写的（{number}）"
    )


@pytest.mark.case("KNB-L01")
def test_knb_l01(
    lab: Lab, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    shelves = Shelves(lab)
    made = shelves.set("压测集")
    bases = [shelves.base(f"第{n}库", made["id"]) for n in range(20)]
    docs: list[str] = []
    began = time.monotonic()
    for n, base in enumerate(bases):
        docs += shelves.upload(base, range(n * 20, n * 20 + 20), 6)
    until(lambda: shelves.done(docs), READY_S, 5)
    print(f"400 篇 {time.monotonic() - began:.0f} 秒入库")
    probe = "第 7 号规定里，考勤事项几天以内办完"
    config = shelves.api.get(f"{KB}/datasets/{bases[0]}")["retrieval_config"]
    paths = {ONE: f"{KB}/datasets/{bases[0]}/hit-testing", WHOLE: f"{KB}/retrieve"}
    more = {ONE: {"retrieval_config": config}, WHOLE: {"dataset_ids": bases}}
    tiers = {ONE: (10, 25, 50), WHOLE: (5, 10, 20)}

    def ask(way: str, query: str) -> dict[str, Any]:
        body = {"query": query} | more[way]
        return {"name": "检索", "method": "POST", "path": paths[way], "body": body}

    def answer(way: str) -> str:
        return first(shelves.api.post(paths[way], ask(way, probe)["body"]))

    quiet = {way: answer(way) for way in paths}
    found: dict[str, Any] = {}
    unlike, number = [], 0
    (now,) = lab.rows("SELECT now() AS at", KB_DB)
    for way, sizes in tiers.items():
        for workers in sizes:
            tier, start = f"{way}，同时 {workers} 个", time.time()
            rounds = [[ask(way, asked(n))] for n in range(number, number + 4000)]
            number += 4000
            given = lane(tier, [shelves.api], rounds, workers=workers, seconds=BUSY_S)
            pressed = press(cluster, stats, given)
            found[tier] = {
                "每秒": round(stats.count(f"{tier} 检索") / BUSY_S, 1),
                "知识库": server.peak("atlas-knowledge-", start),
                "向量库": server.peak("qdrant", start),
                **server.summary(start),
                **pressed,
            }
            if (again := answer(way)) != quiet[way]:
                unlike.append(f"{tier}：{quiet[way]} → {again}")
    logged = lab.rows(
        "SELECT count(*) AS n FROM kb_retrieval WHERE created_at >= %(t)s"
        " AND dataset_uuids::text LIKE %(b)s AND query LIKE '%%号规定是怎么写的%%'",
        KB_DB,
        t=now["at"],
        b=f"%{bases[0]}%",
    )[0]["n"]
    sent = sum(stats.count(f"{tier} 检索") for tier in found)
    passed = sent - sum(stats.failed().values())
    kept({"用时": stats.lines(), "每一档": found, "记录": logged, "成功": passed, "变了": unlike})
    short = {}
    for way, (workers, limit, least) in NEEDED.items():
        took = stats.at(f"{way}，同时 {workers} 个 检索")
        best = max(f["每秒"] for t, f in found.items() if t.startswith(way))
        if took > limit or best < least:
            short[way] = {"95%": round(took, 2), "最多每秒": best}
    assert (stats.failed(), unlike, logged) == ({}, [], passed)
    assert short == {}


def first(found: dict[str, Any]) -> str:
    rows = found["records"]
    return rows[0]["segment_uuid"] if rows else ""


@pytest.mark.case("KNB-L02")
def test_knb_l02(
    lab: Lab, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    shelves = Shelves(lab)
    made = shelves.set("大批上传")
    ready, bulk, small = (shelves.base(n, made["id"]) for n in ("能查的库", "大库", "小库"))
    first_docs = shelves.upload(ready, range(20), 6)
    until(lambda: shelves.done(first_docs), READY_S, 3)
    agent = lab.agent("只回一句")
    config = shelves.api.get(f"{KB}/datasets/{ready}")["retrieval_config"]

    asks = [
        [
            {
                "name": "检索",
                "method": "POST",
                "path": f"{KB}/datasets/{ready}/hit-testing",
                "body": {"query": asked(n), "retrieval_config": config},
            }
        ]
        for n in range(500)
    ]

    def talk(what: str) -> None:
        run = lab.ask(MEMBER, lab.thread(MEMBER, agent), "只回复两个字：收到")
        done = lab.finished(MEMBER, run)
        assert done["status"] == "succeeded", done
        stats.add(f"{what} 对话首字", first_words(lab, run))

    press(cluster, stats, lane("平时", [shelves.api], asks, count=20))
    for _ in range(5):
        talk("平时")
    start, began = time.time(), time.monotonic()
    docs: list[str] = []
    for part in range(10):
        with stats.timed("上传 20 份"):
            docs += shelves.upload(bulk, range(1000 + part * 20, 1020 + part * 20), 34)
    going = threading.Event()

    def talking() -> None:
        while not going.wait(2):
            talk("入库时")

    def searching() -> list[dict[str, Any]]:
        return [lane("入库时", [shelves.api], asks, seconds=28, every_s=3)]

    chatting = threading.Thread(target=talking)
    chatting.start()
    try:
        with meanwhile(cluster, stats, shelves.api, searching):
            alone = shelves.upload(small, range(5000, 5001), 34)
            mine = until(lambda: shelves.done(alone), READY_S, 1)
            left = shelves.states(docs)
            until(lambda: shelves.done(docs) or not server.fine, READY_S, 3)
    finally:
        going.set()
        chatting.join()
    rows = lab.rows(
        "SELECT extract(epoch FROM completed_at - created_at) AS s FROM kb_document"
        " WHERE uuid::text = ANY(%(d)s) ORDER BY 1",
        KB_DB,
        d=docs,
    )
    kept(
        {
            "用时": stats.lines(),
            "200 份全部入库": round(time.monotonic() - began),
            "每份的中间值": round(float(rows[100]["s"])),
            "最慢一份": round(float(rows[-1]["s"])),
            "另一个人的 1 份": round(mine),
            "那时大批的状态": left,
            "最后": shelves.states(docs),
            "入库进程": server.peak("atlas-knowledge-worker", start),
            "知识库": server.peak("atlas-knowledge-", start),
            **server.summary(start),
        }
    )
    assert shelves.states(docs) == {"completed": 200}
    slow = {
        "检索 95%": (stats.at("入库时 检索"), 3),
        "对话首字": (stats.at("入库时 对话首字", 50), 2 * stats.at("平时 对话首字", 50)),
        "另一个人的": (mine, 120),
    }
    assert {k: v for k, v in slow.items() if v[0] > v[1]} == {}
    assert stats.failed() == {}
