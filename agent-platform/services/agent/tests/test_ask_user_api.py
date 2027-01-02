from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from httpx import ASGITransport

from tests.fake_uc import AS_USER
from tests.fakes import TurnModel, both, results_of, says, tool_call_chunk
from tests.test_runs_api import wait_for_status

QUESTIONS = [
    {
        "question": "你要做哪类工作流？",
        "header": "业务场景",
        "options": [
            {"label": "审批流", "description": "最常见", "recommended": True},
            {"label": "工单流转", "description": "受理、派单、处理"},
        ],
    }
]
SPEC = {
    "system_prompt": "p",
    "model": {"model": "claude-opus-5"},
    "tool_names": [ASK_USER_QUESTION],
}


def make_app():
    model = TurnModel(
        scripts=[
            [tool_call_chunk(ASK_USER_QUESTION, json.dumps({"questions": QUESTIONS}), "c1")],
            [says("需求摘要：……")],
        ]
    )
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    app.state.test_model = model
    return app


@pytest.fixture
async def app():
    return make_app()


@pytest.fixture
async def client(app) -> httpx.AsyncClient:
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as c:
        yield c


async def _start(client: httpx.AsyncClient) -> tuple[str, dict]:
    agent = await client.post("/v1/agents", json={"slug": "asker", "name": "提问", "spec": SPEC})
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})
    res = await client.post(
        f"/v1/threads/{thread.json()['id']}/runs",
        json={"content": [{"type": "text", "text": "做个工作流的原型"}]},
    )
    run_id = res.json()["run_id"]
    for _ in range(60):
        pending = (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"]
        if pending:
            return run_id, pending[0]
        await asyncio.sleep(0.1)
    raise AssertionError("没等到待回答的问题")


def _answer_seen_by_model(app) -> str:
    answers = [results_of(request).get("c1") for request in app.state.test_model.seen]
    assert answers[-1], "模型没有看到提问的结果"
    return answers[-1]


async def test_an_answer_resumes_the_run_and_reaches_the_model(
    client: httpx.AsyncClient, app
) -> None:
    run_id, pending = await _start(client)
    assert pending["kind"] == "question"
    assert pending["args"]["questions"][0]["header"] == "业务场景"
    for _ in range(100):
        run = (await client.get(f"/v1/runs/{run_id}")).json()
        if run["status"] == "suspended":
            break
        await asyncio.sleep(0.1)
    assert run["status"] == "suspended", run

    res = await client.post(
        f"/v1/runs/{run_id}/approvals/{pending['id']}",
        json={"decision": "approved", "answers": [{"selected": ["工单流转"]}]},
    )
    assert res.status_code == 200, res.text
    assert (await wait_for_status(client, run_id))["status"] == "succeeded"
    answer = _answer_seen_by_model(app).splitlines()[1]
    assert answer == "1. 业务场景（你要做哪类工作流？）→ 工单流转"


async def test_answers_that_do_not_fit_are_refused(client: httpx.AsyncClient) -> None:
    run_id, pending = await _start(client)
    url = f"/v1/runs/{run_id}/approvals/{pending['id']}"
    body = {"decision": "approved", "answers": [{"selected": ["BPMN"]}]}
    bad = await client.post(url, json=body)
    assert bad.status_code == 400, bad.text
    assert bad.json()["code"] == "INVALID_ANSWERS"
    assert (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"]


async def test_a_blind_approval_takes_the_recommendations(client: httpx.AsyncClient, app) -> None:
    run_id, pending = await _start(client)
    res = await client.post(
        f"/v1/runs/{run_id}/approvals/{pending['id']}", json={"decision": "approved"}
    )
    assert res.status_code == 200, res.text
    assert (await wait_for_status(client, run_id))["status"] == "succeeded"
    assert _answer_seen_by_model(app).splitlines()[1] == (
        "1. 业务场景（你要做哪类工作流？）→ 审批流（用户没有逐题作答，按你的推荐）"
    )


async def _undecided(client: httpx.AsyncClient, run_id: str, segments: int) -> list[list[str]]:
    started: list[list[str]] = []
    for _ in range(100):
        trace = (await client.get(f"/v1/runs/{run_id}/trace")).json()["data"]
        started = [event["data"]["undecided"] for event in trace if event["type"] == "run.started"]
        run = (await client.get(f"/v1/runs/{run_id}")).json()
        if len(started) == segments and run["status"] in ("suspended", "succeeded"):
            return started
        await asyncio.sleep(0.1)
    raise AssertionError(f"没等到第 {segments} 段：{started}")


async def test_a_resumed_segment_tells_the_page_what_is_still_undecided(
    client: httpx.AsyncClient, app
) -> None:
    asked = json.dumps({"questions": QUESTIONS})
    app.state.test_model.scripts[0] = [
        both(*(tool_call_chunk(ASK_USER_QUESTION, asked, call) for call in ("c1", "c2")))
    ]
    run_id, _ = await _start(client)
    await _undecided(client, run_id, 1)
    approvals = f"/v1/runs/{run_id}/approvals"
    first, second = (await client.get(approvals)).json()["data"]

    await client.post(f"{approvals}/{first['id']}", json={"decision": "approved"})
    assert await _undecided(client, run_id, 2) == [[], [second["id"]]]
    await client.post(f"{approvals}/{second['id']}", json={"decision": "approved"})
    assert await _undecided(client, run_id, 3) == [[], [second["id"]], []]
