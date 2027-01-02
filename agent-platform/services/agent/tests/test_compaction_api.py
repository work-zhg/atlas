from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.api.v1.threads import _relay
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.errors import ThreadLocked
from atlas_agent.executor.compose import build_executor
from atlas_agent.repositories.ledger import LedgerRepository
from atlas_agent.repositories.run import RunRepository
from atlas_agent.repositories.thread_context import ThreadContextRepository
from atlas_agent.services.thread_serial import ThreadSerial
from atlas_agent.settings import get_settings
from atlas_engine.contracts.model import ModelRequest, Reply
from httpx import ASGITransport

from tests.fake_uc import AS_USER
from tests.fakes import TurnModel, says, text_model, told
from tests.test_runs_api import wait_for_status

SUMMARY = "用户问了几个问题，都答过了。"


class Talker(TurnModel):
    async def ask(self, request: ModelRequest) -> Reply:
        return await text_model(f"<summary>{SUMMARY}</summary>").ask(request)


@pytest.fixture
def model() -> TurnModel:
    return Talker(scripts=[[says("好的。")]])


@pytest.fixture
async def client(model: TurnModel) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def _thread_with_messages(client: httpx.AsyncClient, rounds: int) -> str:
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "compact-host",
            "name": "长会话",
            "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"], "title": "t"})
    tid = thread.json()["id"]
    for i in range(rounds):
        await _say(client, tid, f"第 {i} 问")
    return tid


async def _say(client: httpx.AsyncClient, tid: str, text: str) -> None:
    res = await client.post(
        f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": text}]}
    )
    assert (await wait_for_status(client, res.json()["run_id"]))["status"] == "succeeded"


async def _compact(client: httpx.AsyncClient, tid: str) -> httpx.Response:
    return await client.post(f"/v1/threads/{tid}/compact", json={})


async def test_early_talk_becomes_a_summary_and_the_original_stays(
    client: httpx.AsyncClient, model: TurnModel
) -> None:
    tid = await _thread_with_messages(client, rounds=3)
    before = (await client.get(f"/v1/threads/{tid}/messages")).json()["data"]

    done = await _compact(client, tid)
    assert done.status_code == 200, done.text
    assert done.json()["summary"] == SUMMARY and done.json()["messages_summarized"] == 4
    shown = (await client.get(f"/v1/threads/{tid}/context")).json()["summary"]
    assert shown == {"present": True, "chars": len(SUMMARY), "compact_count": 1}
    after = (await client.get(f"/v1/threads/{tid}/messages")).json()["data"]
    assert after == before, "压缩动了原来的消息"

    await _say(client, tid, "接着问")
    asked = told(model.seen[-1])
    assert SUMMARY in asked and "第 2 问" in asked and "接着问" in asked
    assert "第 0 问" not in asked and "第 1 问" not in asked


async def test_a_second_summary_takes_the_place_of_the_first(
    client: httpx.AsyncClient, model: TurnModel
) -> None:
    tid = await _thread_with_messages(client, rounds=2)
    assert (await _compact(client, tid)).status_code == 200
    await _say(client, tid, "第 2 问")
    assert (await _compact(client, tid)).status_code == 200
    async with get_sessionmaker()() as session:
        context = await ThreadContextRepository(session).get(UUID(tid))
    assert context is not None and context.compact_count == 2 and context.opening is None
    await _say(client, tid, "第 3 问")
    asked = told(model.seen[-1])
    assert asked.count(SUMMARY) == 1 and "第 1 问" not in asked and "第 2 问" in asked


async def test_a_short_talk_is_left_as_it_is(client: httpx.AsyncClient) -> None:
    tid = await _thread_with_messages(client, rounds=1)
    refused = await _compact(client, tid)
    assert refused.status_code == 409, refused.text
    async with get_sessionmaker()() as session:
        rows = await LedgerRepository(session).rows(UUID(tid))
    assert [row.kind for row in rows] == ["user", "reply"]


async def test_manual_compaction_occupies_the_thread(client: httpx.AsyncClient) -> None:
    tid = UUID(await _thread_with_messages(client, rounds=1))
    message = {"content": [{"type": "text", "text": "压缩期间发的"}]}

    async with get_sessionmaker()() as session:
        serial = ThreadSerial(RunRepository(session), _relay(get_settings()), lease_s=30)
        async with serial.hold(tid):
            busy = await client.post(f"/v1/threads/{tid}/runs", json=message)
            assert busy.status_code == 409, busy.text
            with pytest.raises(ThreadLocked):
                async with serial.hold(tid):
                    pass

    sent = await client.post(f"/v1/threads/{tid}/runs", json=message)
    assert sent.status_code < 300, sent.text
    await wait_for_status(client, sent.json()["run_id"])
