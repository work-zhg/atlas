from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.kit import until
from atlas_itest.load import Server, spread
from conftest import ATLAS, MEMBER, WORKER, Lab
from preset import quota, roomy

RUNNING, COUNT, PLAIN_COUNT = 5, 20, 5


@pytest.mark.case("APR-L01")
def test_apr_l01(lab: Lab, ops: Api, server: Server, kept: Callable[[Any], None]) -> None:
    writer = lab.agent("写文件", WORKER, ["filesystem"], mode="manual")
    talker = lab.agent("只回一句")
    api = lab.api(MEMBER)
    names = [f"{lab.mark}-{n}.txt" for n in range(COUNT)]

    def states(runs: list[str]) -> list[dict[str, Any]]:
        return lab.rows(
            "SELECT status, owner, extract(epoch FROM started_at - created_at) AS wait"
            " FROM run WHERE run_uuid = ANY(%(r)s::uuid[])",
            r=runs,
        )

    with roomy(ops, lab), quota(ops, lab, RUNNING):
        with ThreadPoolExecutor(COUNT) as pool:
            threads = list(pool.map(lambda _: lab.thread(MEMBER, writer), names))
            asks = [f"写一个文件 {n}，内容是「已批」，然后只回复「写好了」" for n in names]
            runs = list(pool.map(lambda t, a: lab.ask(MEMBER, t, a), threads, asks))
        until(lambda: all(s["status"] == "suspended" for s in states(runs)), 900, 2)
        held = states(runs)
        used = lab.rows(
            "SELECT count(*) AS n FROM run WHERE tenant_uuid = %(t)s AND status = 'running'",
            t=lab.company.id,
        )[0]["n"]
        with ThreadPoolExecutor(PLAIN_COUNT) as pool:
            chats = list(pool.map(lambda _: lab.thread(MEMBER, talker), range(PLAIN_COUNT)))
            plain = list(pool.map(lambda t: lab.ask(MEMBER, t, "只回复两个字：收到"), chats))
            said = list(pool.map(lambda r: lab.finished(MEMBER, r), plain))
        waits = sorted(round(float(s["wait"]), 1) for s in states(plain))
        cards = {r: api.get(f"{ATLAS}/runs/{r}/approvals")["data"] for r in runs}
        assert all(len(c) == 1 for c in cards.values())

        def approve(run: str) -> Any:
            path = f"{ATLAS}/runs/{run}/approvals/{cards[run][0]['id']}"
            return api.post(path, {"decision": "approved"})

        began = time.monotonic()
        spread([lambda r=r: approve(r) for r in runs], 5)
        approved = time.monotonic() - began

        def ended(run: str) -> tuple[str, float]:
            found = lab.finished(MEMBER, run, 900)
            return found["status"], round(time.monotonic() - began, 1)

        with ThreadPoolExecutor(COUNT) as pool:
            done = list(pool.map(ended, runs))
    written = lab.rows(
        "SELECT run_uuid, count(*) AS n FROM run_event WHERE type = 'file.written'"
        " AND run_uuid = ANY(%(r)s::uuid[]) GROUP BY 1",
        r=runs,
    )
    decided = lab.rows(
        "SELECT status, count(*) AS n FROM approval WHERE run_uuid = ANY(%(r)s::uuid[]) GROUP BY 1",
        r=runs,
    )
    took = sorted(t for _, t in done)
    kept(
        {
            "规模": f"配额 {RUNNING}，{COUNT} 个等批准，{PLAIN_COUNT} 轮普通对话（缩小）",
            "等批准时占的名额": used,
            "普通对话等着开始的秒数": waits,
            "批准 20 条用了": round(approved, 1),
            "批准到做完": {"中间值": took[len(took) // 2], "最慢": took[-1]},
            "每个文件写了几次": sorted({w["n"] for w in written}),
            **server.summary(),
        }
    )
    assert {(s["status"], s["owner"]) for s in held} == {("suspended", None)}
    assert (used, [s["status"] for s in said]) == (0, ["succeeded"] * PLAIN_COUNT)
    assert waits[-1] <= 2
    assert [s for s, _ in done] == ["succeeded"] * COUNT
    assert decided == [{"status": "approved", "n": COUNT}]
    assert (len(written), {w["n"] for w in written}) == (COUNT, {1})
