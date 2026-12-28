from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.load import Server, crowd
from conftest import ADMIN, ATLAS, WORKER, Lab
from preset import roomy

ORDER = (
    "用命令工具分两次调用，依次执行这两条，不要合并：echo 好 > a.txt；cat a.txt。最后只回复「完成」"
)
TIERS, FULL, IDLE_S = (2, 4, 8, 12), 8, 1800
ENDS = ("succeeded", "failed", "cancelled", "interrupted")


@pytest.mark.case("SBX-L01")
def test_sbx_l01(
    lab: Lab, ops: Api, cluster: Cluster, server: Server, kept: Callable[[Any], None]
) -> None:
    label = "agent"
    _, people = crowd(lab.config, label, ADMIN, 100, {"atlas": "ATLAS_MEMBER"})
    fresh = iter(people)
    agent = lab.agent("跑命令", WORKER, ["bash"], readers=())
    subjects = [{"type": "user", "id": p.id} for p in people[: sum(TIERS)]]
    lab.api("甲构建者").post(
        f"{ATLAS}/agents/{agent.id}/grants", {"level": "READ", "subjects": subjects}
    )

    def boxes() -> int:
        (row,) = lab.rows(
            "SELECT count(*) AS n FROM user_sandbox WHERE tenant_uuid = %(t)s", t=lab.company.id
        )
        return row["n"]

    def pods() -> int:
        mine = f"atlas.managed=true,atlas.tenant={lab.company.id}"
        return len(cluster.kubectl(f"-n atlas-sbx get pod -l {mine} -o name").split())

    def one(api: Api) -> dict[str, Any]:
        thread = api.post(f"{ATLAS}/threads", {"agent_id": agent.id})["id"]
        body = {"content": [{"type": "text", "text": ORDER}], "approval_mode": None}
        began = time.monotonic()
        run = api.post(f"{ATLAS}/threads/{thread}/runs", body)["run_id"]
        until(lambda: api.get(f"{ATLAS}/runs/{run}")["status"] in ENDS, 900, 1)
        took = round(time.monotonic() - began, 1)
        state = api.get(f"{ATLAS}/runs/{run}")
        api.close()
        steps = lab.events(run, "tool.started", "tool.completed", "tool.failed")
        (first,) = lab.rows(
            "SELECT extract(epoch FROM min(ts) FILTER (WHERE type <> 'tool.started')"
            " - min(ts) FILTER (WHERE type = 'tool.started')) AS s FROM run_event"
            " WHERE run_uuid = %(r)s AND type LIKE 'tool.%%'",
            r=run,
        )
        failed = [str(e["data"])[:300] for e in steps if e["type"] == "tool.failed"]
        return {
            "状态": state["status"],
            "整轮": took,
            "第一条命令（含建沙箱）": round(float(first["s"] or 0), 1),
            "没成的": failed or (state.get("error") and [str(state["error"])[:300]]) or [],
        }

    found: dict[str, Any] = {}
    with roomy(ops, lab):
        time.sleep(10)
        for tier in TIERS:
            if boxes() + tier > FULL and boxes():
                until(lambda: boxes() == 0, IDLE_S, 15)
            group = [
                Api(lab.config.base_url, lab.company.code, p.account, p.password)
                for p in islice(fresh, tier)
            ]
            began = time.time()
            with ThreadPoolExecutor(tier) as pool:
                rows = list(pool.map(one, group))
            passed = [r for r in rows if r["状态"] == "succeeded" and not r["没成的"]]
            found[f"{tier} 人"] = {
                "成功": len(passed),
                "整轮": sorted(r["整轮"] for r in rows),
                "第一条命令": sorted(r["第一条命令（含建沙箱）"] for r in passed),
                "没成的说法": sorted({t for r in rows for t in r["没成的"]})[:3],
                "沙箱行数": boxes(),
                "沙箱 Pod": pods(),
                **server.summary(began),
            }
            print(tier, found[f"{tier} 人"])
            if not server.fine:
                break
    gone = until(lambda: boxes() == 0, IDLE_S, 15) if server.fine else -1
    kept({"每一档": found, "闲置多久收回": round(gone), "收回以后的 Pod": pods()})
    assert server.fine
    assert [found[f"{t} 人"]["成功"] for t in TIERS] == [2, 4, 8, 8]
    full = found["12 人"]["没成的说法"]
    assert full and all("8" in t and "沙箱" in t for t in full)
    assert max(f["沙箱行数"] for f in found.values()) <= FULL
