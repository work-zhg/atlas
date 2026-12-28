from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from atlas_itest.api import Api
from atlas_itest.load import Server, Stats
from conftest import MEMBER, Lab
from preset import roomy

MODEL = "/model/api/v1"
LIMIT, SENT, WORKERS = 60, 300, 20


@pytest.mark.case("MDL-L02")
def test_mdl_l02(
    lab: Lab, ops: Api, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    api = lab.api(MEMBER)
    url = api.get(f"{MODEL}/me")["gateway_url"].rstrip("/")
    body = {"label": lab.named("抢限额"), "models": [lab.config.chat_model], "rpm": LIMIT}
    made = api.post(f"{MODEL}/keys/me", body)
    ask = {
        "model": lab.config.chat_model,
        "max_tokens": 1,
        "messages": [{"role": "user", "content": "好"}],
    }
    head = {"x-api-key": made["secret"], "anthropic-version": "2023-06-01"}
    minutes: list[dict[str, Any]] = []
    says: set[str] = set()
    with roomy(ops, lab), httpx.Client(timeout=120, trust_env=False, headers=head) as http:

        def one(_: int) -> str:
            with stats.timed("一次调用"):
                answer = http.post(f"{url}/v1/messages", json=ask)
            if answer.status_code != 200:
                says.add(answer.json()["error"]["message"][:120])
            return str(answer.status_code)

        time.sleep(10)
        for _ in range(2):
            time.sleep(61 - time.time() % 60)
            began = time.time()
            with ThreadPoolExecutor(WORKERS) as pool:
                codes = Counter(pool.map(one, range(SENT)))
            took = time.time() - began
            minutes.append({"结果": dict(codes), "用了几秒": round(took, 1)})
    calls = lab.rows(
        "SELECT status, count(*) AS n FROM gw_model_call WHERE key_uuid = %(k)s GROUP BY 1",
        "atlas_modelgateway",
        k=made["key"]["id"] if "key" in made else made["id"],
    )
    kept(
        {
            "每一分钟": minutes,
            "调用记录": calls,
            "被拒绝的说法": sorted(says)[:3],
            "用时": stats.lines(),
            "模型网关": server.peak("atlas-llmgateway"),
            **server.summary(),
        }
    )
    assert all(m["用了几秒"] < 59 for m in minutes), "跨到下一分钟了，这次不算"
    assert [m["结果"] for m in minutes] == [{"200": LIMIT, "429": SENT - LIMIT}] * 2
    assert {c["status"]: c["n"] for c in calls}["ok"] == 2 * LIMIT
