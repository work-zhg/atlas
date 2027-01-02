from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import RunState
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from atlas_engine.runtime import TurnBuilder, TurnStart
from httpx import ASGITransport
from sqlalchemy import select

from tests.fake_uc import AS_USER
from tests.fakes import says
from tests.test_runs_api import wait_for_status

from .fakes import TurnModel, tool_call_chunk

TODOS = [
    {"content": "查资料", "status": "completed"},
    {"content": "写报告", "status": "in_progress"},
]


SPEC = {
    "system_prompt": "p",
    "model": {"model": "claude-opus-5"},
    "tool_names": ["write_todos"],
    "approval": {"default_mode": "plan"},
}


@pytest.fixture
async def client_and_states(monkeypatch: pytest.MonkeyPatch):
    todos_args = json.dumps({"todos": TODOS}, ensure_ascii=False)
    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_todos", todos_args, "c0")],
            [tool_call_chunk("exit_plan_mode", '{"plan":"先查资料再写报告"}', "c1")],
            [says("办完了")],
        ]
    )
    states: list[dict[str, Any]] = []
    real = TurnBuilder.build

    def spy(self: TurnBuilder, spec: Any, caps: Any, start: TurnStart, journal: Any) -> Any:
        states.append(dict(start.state))
        return real(self, spec, caps, start, journal)

    monkeypatch.setattr(TurnBuilder, "build", spy)

    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c, states


async def _stored(run_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(RunState.key, RunState.value).where(RunState.run_uuid == UUID(run_id))
        )
        return dict(rows.all())


async def test_todos_are_stored_and_handed_back_to_the_resumed_segment(client_and_states) -> None:
    client, states = client_and_states
    agent = await client.post("/v1/agents", json={"slug": "planner", "name": "规划", "spec": SPEC})
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"], "title": "t"})
    thread_id = thread.json()["id"]
    res = await client.post(
        f"/v1/threads/{thread_id}/runs", json={"content": [{"type": "text", "text": "写份报告"}]}
    )
    run_id = res.json()["run_id"]

    approval_id = None
    for _ in range(60):
        pending = (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"]
        if pending:
            approval_id = pending[0]["id"]
            break
        await asyncio.sleep(0.1)
    assert approval_id is not None, "没等到计划审批"

    assert (await _stored(run_id))["todos"] == TODOS

    res = await client.post(
        f"/v1/runs/{run_id}/approvals/{approval_id}",
        json={"decision": "approved", "approval_mode": "auto"},
    )
    assert res.status_code == 200, res.text
    run = await wait_for_status(client, run_id)
    assert run["status"] == "succeeded", run

    assert states[0] == {}
    assert states[1]["todos"] == TODOS

    assert (await client.delete(f"/v1/threads/{thread_id}")).status_code == 204
    assert await _stored(run_id) == {}
