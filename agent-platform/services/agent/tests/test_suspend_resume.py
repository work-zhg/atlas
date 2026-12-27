from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import Message, Run
from atlas_agent.db.session import fetch_one, get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.executor.scheduling import RunWorker
from atlas_agent.settings import get_settings
from atlas_jobs import JobContext, NoParams
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk
from sqlalchemy import select

from tests.fake_uc import AS_USER

from .fakes import JUDGE_MODEL, TurnModel, allow_judge, bind_allowing_judge, tool_call_chunk

PARENT_MODEL = "claude-sonnet-5"
CHILD_MODEL = "claude-haiku-4-5"


def _task_call(brief: str, name: str, call_id: str) -> AIMessageChunk:
    args = json.dumps({"description": brief, "subagent_type": name}, ensure_ascii=False)
    return tool_call_chunk("task", args, call_id)


def make_app(parent: TurnModel, child: TurnModel):
    app = create_app()
    settings = get_settings()
    models = {PARENT_MODEL: parent, CHILD_MODEL: child, JUDGE_MODEL: allow_judge()}

    def builder(model_spec, **_kw):
        return models.get(model_spec.model, child)

    app.state.executor = build_executor(get_sessionmaker(), settings, model_builder=builder)
    return app


async def _recover(executor: Any) -> None:
    await executor.recovery.execute(
        JobContext(job_name="test", fired_at=datetime.now(UTC)), NoParams()
    )


@pytest.fixture
async def client_factory():
    clients: list[httpx.AsyncClient] = []
    executors: list[RunWorker] = []

    async def make(parent: TurnModel, child: TurnModel) -> tuple[httpx.AsyncClient, RunWorker]:
        await bind_allowing_judge()
        app = make_app(parent, child)
        c = httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
        )
        clients.append(c)
        executors.append(app.state.executor)
        return c, app.state.executor

    yield make
    for executor in executors:
        await executor.shutdown()
    for c in clients:
        await c.aclose()


async def setup_thread(client: httpx.AsyncClient) -> str:
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "delegator",
            "name": "委派者",
            "spec": {
                "system_prompt": "你会委派任务。",
                "model": {"model": PARENT_MODEL},
                "tool_names": ["task"],
                "subagents": [
                    {
                        "name": "coder",
                        "description": "写代码",
                        "system_prompt": "你是 coder。",
                        "model": {"model": CHILD_MODEL},
                        "session_mode": "persistent",
                    }
                ],
            },
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})
    return thread.json()["id"]


async def start_run(client: httpx.AsyncClient, thread_id: str, prompt: str) -> str:
    accepted = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": prompt}]},
    )
    assert accepted.status_code == 202, accepted.text
    return accepted.json()["run_id"]


async def wait_status(
    client: httpx.AsyncClient, run_id: str, wanted: set[str], *, timeout: float = 20.0
) -> dict[str, Any]:
    deadline = asyncio.get_running_loop().time() + timeout
    last: dict[str, Any] = {}
    while asyncio.get_running_loop().time() < deadline:
        last = (await client.get(f"/v1/runs/{run_id}")).json()
        if last.get("status") in wanted:
            return last
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} 未进入 {wanted}，停在 {last.get('status')!r}")


TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}


def _delegating_parent() -> TurnModel:
    return TurnModel(
        scripts=[
            [_task_call("写个排序函数", "coder", "c1")],
            [AIMessageChunk(content="coder 说结论是 42，我照着回答。")],
        ]
    )


async def events_of(run_id: str) -> list:
    from atlas_agent.db.models import RunEvent

    async with get_sessionmaker()() as session:
        stmt = select(RunEvent).where(RunEvent.run_uuid == UUID(run_id)).order_by(RunEvent.seq)
        return list((await session.execute(stmt)).scalars())


async def test_a_long_delegation_becomes_one_run_in_two_segments(client_factory) -> None:
    parent = _delegating_parent()
    child = TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    client, _ = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")

    final = await wait_status(client, run_id, TERMINAL)
    assert final["status"] == "succeeded", final

    assert parent.call_count == 2

    async with get_sessionmaker()() as session:
        rows = list(
            (
                await session.execute(
                    select(Run).where(
                        Run.thread_uuid == UUID(thread_id), Run.parent_run_uuid.is_(None)
                    )
                )
            ).scalars()
        )
    assert [str(r.run_uuid) for r in rows] == [run_id]


async def test_an_approved_delegation_finishes_and_leaves_no_empty_message(client_factory) -> None:
    parent = _delegating_parent()
    child = TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    client, _ = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    accepted = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={
            "content": [{"type": "text", "text": "帮我写个排序函数"}],
            "approval_mode": "manual",
        },
    )
    assert accepted.status_code == 202, accepted.text
    run_id = accepted.json()["run_id"]
    await wait_status(client, run_id, {"suspended"})
    waiting = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert waiting["title"] == "帮我写个排序函数"

    [asked] = [e for e in await events_of(run_id) if e.type == "approval.required"]
    approved = await client.post(
        f"/v1/runs/{run_id}/approvals/{asked.data['approval_id']}", json={"decision": "approved"}
    )
    assert approved.status_code == 200, approved.text

    final = await wait_status(client, run_id, TERMINAL)
    assert final["status"] == "succeeded", final
    assert parent.call_count == 2
    async with get_sessionmaker()() as session:
        stmt = select(Message).where(Message.thread_uuid == UUID(thread_id))
        stored = list((await session.execute(stmt)).scalars())
    assert all(any(b.get("text") or b.get("type") != "text" for b in m.content) for m in stored)


async def test_the_run_passes_through_suspended(client_factory) -> None:
    parent = _delegating_parent()
    child = TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    client, _executor = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    types = [e.type for e in await events_of(run_id)]
    assert "run.suspended" in types, types
    assert types.index("run.suspended") < types.index("run.finished")


async def test_event_seq_keeps_climbing_across_segments(client_factory) -> None:
    client, _ = await client_factory(
        _delegating_parent(), TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    final = await wait_status(client, run_id, TERMINAL)

    events = await events_of(run_id)
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs), seqs
    assert len(seqs) == len(set(seqs)), f"seq 有重复：{seqs}"
    assert seqs[0] >= 1

    assert final["last_seq"] >= seqs[-1]


async def test_thread_seq_is_assigned_and_ordered(client_factory) -> None:
    client, _ = await client_factory(
        _delegating_parent(), TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    events = await events_of(run_id)
    tseqs = [e.thread_seq for e in events]
    assert all(t > 0 for t in tseqs), f"有事件没盖会话序号：{tseqs}"
    assert tseqs == sorted(tseqs)
    assert len(tseqs) == len(set(tseqs))


async def test_deltas_are_archived_one_row_per_block(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [
                AIMessageChunk(content="我派 coder "),
                AIMessageChunk(content="去写。"),
                _task_call("写个排序函数", "coder", "c1"),
            ],
            [AIMessageChunk(content="coder 说结论是 "), AIMessageChunk(content="42。")],
        ]
    )
    client, _ = await client_factory(
        parent, TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    events = await events_of(run_id)
    deltas = [e for e in events if e.type == "message.delta"]
    assert [d.data["text"] for d in deltas] == ["我派 coder 去写。", "coder 说结论是 42。"], [
        d.data for d in deltas
    ]
    started = next(e for e in events if e.type == "subagent.started")
    assert deltas[0].thread_seq < started.thread_seq < deltas[1].thread_seq
    assert "thinking.delta" not in {e.type for e in events}


async def test_sub_run_events_land_in_the_parent_thread(client_factory) -> None:
    from atlas_agent.db.models import RunEvent

    client, _ = await client_factory(
        _delegating_parent(), TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    async with get_sessionmaker()() as session:
        children = list(
            (
                await session.execute(select(Run).where(Run.parent_run_uuid == UUID(run_id)))
            ).scalars()
        )
        assert children, "应当有子 run"
        rows = list(
            (
                await session.execute(
                    select(RunEvent).where(RunEvent.run_uuid == children[0].run_uuid)
                )
            ).scalars()
        )

    assert rows, "子 run 的事件没有归档"
    assert all(r.thread_uuid == UUID(thread_id) for r in rows), (
        "子 run 的事件归到了子会话名下，父会话的流里看不到它们"
    )
    assert all(r.depth == 1 for r in rows), [r.depth for r in rows]


async def test_usage_accumulates_across_segments(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [
                _task_call("写个排序函数", "coder", "c1"),
                AIMessageChunk(
                    content="",
                    usage_metadata={
                        "input_tokens": 100,
                        "output_tokens": 10,
                        "total_tokens": 110,
                    },
                ),
            ],
            [
                AIMessageChunk(content="好了。"),
                AIMessageChunk(
                    content="",
                    usage_metadata={
                        "input_tokens": 200,
                        "output_tokens": 20,
                        "total_tokens": 220,
                    },
                ),
            ],
        ]
    )
    client, _ = await client_factory(
        parent, TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    final = await wait_status(client, run_id, TERMINAL)

    assert final["status"] == "succeeded", final
    assert final["total_tokens"] == 330, final
    assert final["step_count"] == 2, final


async def test_the_resumed_segment_sees_the_real_conclusion(client_factory) -> None:
    seen: list[list[Any]] = []

    class Recorder(TurnModel):
        async def _astream(self, messages, *args, **kwargs):  # type: ignore[no-untyped-def]
            seen.append(list(messages))
            async for chunk in super()._astream(messages, *args, **kwargs):
                yield chunk

    parent = Recorder(
        scripts=[
            [_task_call("写个排序函数", "coder", "c1")],
            [AIMessageChunk(content="好了。")],
        ]
    )
    client, _ = await client_factory(
        parent, TurnModel(scripts=[[AIMessageChunk(content="排序函数写好了，用的是快排")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    assert len(seen) == 2, "父模型应当被调用两段"
    second = json.dumps([m.content for m in seen[1]], ensure_ascii=False, default=str)
    assert "__ATLAS_" not in second
    assert "快排" in second, "续跑段必须看到子智能体的真实结论"


async def test_the_stored_history_is_an_ordinary_tool_call(client_factory) -> None:
    client, _ = await client_factory(
        _delegating_parent(), TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)

    async with get_sessionmaker()() as session:
        rows = list(
            (
                await session.execute(
                    select(Message)
                    .where(Message.thread_uuid == UUID(thread_id))
                    .order_by(Message.created_at)
                )
            ).scalars()
        )
    blob = json.dumps([r.content for r in rows], ensure_ascii=False, default=str)
    assert "__ATLAS_" not in blob

    blocks = [b for r in rows for b in (r.content or []) if isinstance(b, dict)]
    uses = [b["id"] for b in blocks if b.get("type") == "tool_use"]
    results = [b for b in blocks if b.get("type") == "tool_result"]
    assert uses == ["c1"]
    assert [b["tool_use_id"] for b in results] == ["c1"], "同一个调用不能有两份结果"
    assert "42" in json.dumps(results[0], ensure_ascii=False)


async def _freeze_as_suspended(run_id: str, *, child_status: str) -> None:
    async with get_sessionmaker()() as session:
        child_id = (
            await session.execute(select(Run.run_uuid).where(Run.parent_run_uuid == UUID(run_id)))
        ).scalar_one()
        await session.execute(
            Run.__table__.update()
            .where(Run.run_uuid == UUID(run_id))
            .values(
                status="suspended",
                finished_at=None,
                waiting_on={"c1": {"reason": "subagent", "token": str(child_id)}},
            )
        )
        await session.execute(
            Run.__table__.update()
            .where(Run.parent_run_uuid == UUID(run_id))
            .values(status=child_status)
        )
        await session.commit()


async def _suspend_a_run(
    client_factory, *, child_status: str = "running"
) -> tuple[httpx.AsyncClient, Any, str, str]:
    client, executor = await client_factory(
        _delegating_parent(), TurnModel(scripts=[[AIMessageChunk(content="结论是 42")]])
    )
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "帮我写个排序函数")
    await wait_status(client, run_id, TERMINAL)
    await _freeze_as_suspended(run_id, child_status=child_status)
    return client, executor, thread_id, run_id


async def test_the_recovery_job_resumes_a_lost_wakeup(client_factory) -> None:
    client, executor, _thread_id, run_id = await _suspend_a_run(
        client_factory, child_status="succeeded"
    )

    await _recover(executor)
    final = await wait_status(client, run_id, TERMINAL)
    assert final["status"] == "succeeded", final


async def test_the_recovery_job_leaves_runs_whose_children_are_still_working(
    client_factory,
) -> None:
    client, executor, _thread_id, run_id = await _suspend_a_run(client_factory)
    await _recover(executor)
    assert (await client.get(f"/v1/runs/{run_id}")).json()["status"] == "suspended"


async def test_cancelling_a_suspended_run_settles_it(client_factory) -> None:
    client, _executor, thread_id, run_id = await _suspend_a_run(client_factory)

    cancelled = await client.post(f"/v1/runs/{run_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text

    final = await wait_status(client, run_id, TERMINAL)
    assert final["status"] == "cancelled", final

    again = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": "换个思路"}]},
    )
    assert again.status_code == 202, again.text


async def test_cancelling_the_parent_cascades_to_the_child(client_factory) -> None:
    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import EventRelay

    client, _executor, _thread_id, run_id = await _suspend_a_run(client_factory)
    async with get_sessionmaker()() as session:
        children = list(
            (
                await session.execute(select(Run).where(Run.parent_run_uuid == UUID(run_id)))
            ).scalars()
        )
    assert children

    await client.post(f"/v1/runs/{run_id}/cancel")

    redis = make_redis(get_settings())
    try:
        relay = EventRelay(redis)
        for child in children:
            cancelled = await relay.is_cancelled(child.run_uuid)
            assert cancelled, f"子 run {child.run_uuid} 没有被级联取消"
    finally:
        await redis.aclose()


async def test_an_approval_during_suspension_reaches_the_thread_stream(
    client_factory,
) -> None:
    from atlas_agent.redisx import make_redis
    from atlas_agent.repositories.event_archive import EventArchive
    from atlas_agent.stream.relay import EventRelay, thread_stream_key
    from atlas_engine.contracts.events import EventFactory, EventType

    _client, _executor, thread_id, run_id = await _suspend_a_run(client_factory)

    async with get_sessionmaker()() as session:
        children = list(
            (
                await session.execute(select(Run).where(Run.parent_run_uuid == UUID(run_id)))
            ).scalars()
        )
    assert children
    sub_run_id = children[0].run_uuid

    async with get_sessionmaker()() as session:
        parent = await fetch_one(session, Run, Run.run_uuid == UUID(run_id))
        assert parent is not None and parent.status == "suspended"

    redis = make_redis(get_settings())
    try:
        relay = EventRelay(redis, ttl_s=get_settings().run_events_ttl_s)
        async with get_sessionmaker()() as session:
            floor = await EventArchive(session).thread_seq_floor(UUID(thread_id))
        event = EventFactory(sub_run_id, _utcnow, base_depth=1).make(
            EventType.APPROVAL_REQUIRED,
            {"approval_id": str(uuid4()), "tool_name": "shell", "args": {}, "reason": "需要确认"},
        )
        stamped = await relay.publish(event, thread_id=UUID(thread_id), floor=floor)

        entries = await redis.xrange(thread_stream_key(UUID(thread_id)))
    finally:
        await redis.aclose()

    payloads = [f["payload"] for _id, f in entries]
    assert any("approval.required" in p for p in payloads), "审批事件没进会话流"
    assert stamped.thread_seq > floor, "会话序号没往前走"
    assert stamped.depth == 1, "没标成子智能体的事件"


def _utcnow():
    from datetime import UTC, datetime

    return datetime.now(UTC)


async def test_a_suspended_run_still_holds_the_thread(client_factory) -> None:
    client, _executor, thread_id, _run_id = await _suspend_a_run(client_factory)

    second = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": "再来一句"}]},
    )
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "THREAD_LOCKED"


def _parallel_parent() -> TurnModel:
    both = AIMessageChunk(
        content="",
        tool_call_chunks=[
            {
                "name": "task",
                "args": json.dumps({"description": "写排序", "subagent_type": "coder"}),
                "id": "c1",
                "index": 0,
            },
            {
                "name": "task",
                "args": json.dumps({"description": "写测试", "subagent_type": "tester"}),
                "id": "c2",
                "index": 1,
            },
        ],
    )
    return TurnModel(scripts=[[both], [AIMessageChunk(content="两边都做完了。")]])


async def _two_subagents_thread(client: httpx.AsyncClient) -> str:
    subagent = {"model": {"model": CHILD_MODEL}, "session_mode": "ephemeral"}
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "fanout",
            "name": "并行委派",
            "spec": {
                "system_prompt": "你会并行委派。",
                "model": {"model": PARENT_MODEL},
                "tool_names": ["task"],
                "subagents": [
                    {
                        "name": "coder",
                        "description": "写代码",
                        "system_prompt": "coder",
                        **subagent,
                    },
                    {
                        "name": "tester",
                        "description": "写测试",
                        "system_prompt": "tester",
                        **subagent,
                    },
                ],
            },
        },
    )
    assert agent.status_code == 201, agent.text
    return (await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})).json()["id"]


async def test_a_child_that_finishes_before_the_parent_suspends_does_not_strand_it(
    client_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.repositories.run_record import RunRecordRepository

    original = RunRecordRepository.suspend
    child_done_first: list[bool] = []

    async def late_suspend(self: Any, run_id: UUID, **kw: Any) -> Any:
        deadline = asyncio.get_running_loop().time() + 10
        done = False
        while not done and asyncio.get_running_loop().time() < deadline:
            async with get_sessionmaker()() as session:
                kids = list(
                    await session.scalars(select(Run.status).where(Run.parent_run_uuid == run_id))
                )
            done = bool(kids) and all(k in TERMINAL for k in kids)
            if not done:
                await asyncio.sleep(0.05)
        child_done_first.append(done)
        return await original(self, run_id, **kw)

    monkeypatch.setattr(RunRecordRepository, "suspend", late_suspend)
    parent = _delegating_parent()
    client, _ = await client_factory(parent, TurnModel(scripts=[[AIMessageChunk(content="42")]]))
    run_id = await start_run(client, await setup_thread(client), "帮我写个排序函数")

    final = await wait_status(client, run_id, TERMINAL)
    assert child_done_first == [True], "没走进「子先结束」的窗口"
    assert final["status"] == "succeeded", final
    assert parent.call_count == 2


async def test_children_finishing_together_resume_the_parent_once(
    client_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.executor.continuation import Continuation
    from atlas_agent.repositories.run_queue import RunQueue

    original_resume = Continuation.resume_if_ready
    original_requeue = RunQueue.requeue
    parent_id: list[UUID] = []
    waiting: list[asyncio.Event] = []
    requeued: list[bool] = []

    async def together(self: Any, run_id: UUID) -> bool:
        if parent_id and run_id == parent_id[0]:
            gate = asyncio.Event()
            waiting.append(gate)
            if len(waiting) % 2 == 0:
                for g in waiting[-2:]:
                    g.set()
            await asyncio.wait({asyncio.ensure_future(gate.wait())}, timeout=3)
        return await original_resume(self, run_id)

    async def counted(self: Any, run_id: UUID) -> bool:
        ok = await original_requeue(self, run_id)
        if parent_id and run_id == parent_id[0]:
            requeued.append(ok)
        return ok

    monkeypatch.setattr(Continuation, "resume_if_ready", together)
    monkeypatch.setattr(RunQueue, "requeue", counted)
    parent = _parallel_parent()
    child = TurnModel(
        scripts=[[AIMessageChunk(content="排好了")], [AIMessageChunk(content="测好了")]]
    )
    client, _ = await client_factory(parent, child)
    thread_id = await _two_subagents_thread(client)
    run_id = await start_run(client, thread_id, "并行写排序和测试")
    parent_id.append(UUID(run_id))

    final = await wait_status(client, run_id, TERMINAL)
    assert final["status"] == "succeeded", final
    assert parent.call_count == 2
    assert requeued.count(True) == 1, requeued
    events = await events_of(run_id)
    assert [e.type for e in events].count("run.started") == 2
    assert not [e for e in events if e.type == "run.resumed"]


async def test_settling_a_cancel_happens_once_and_never_on_a_claimed_run(client_factory) -> None:
    from atlas_agent.executor.continuation import Continuation
    from sqlalchemy import update

    parent = TurnModel(scripts=[[AIMessageChunk(content="好的")], [AIMessageChunk(content="好的")]])
    client, _ = await client_factory(parent, TurnModel(scripts=[]))
    thread_id = await setup_thread(client)
    settle = Continuation(get_sessionmaker(), get_settings(), instance="settle-test")

    async def set_status(run_id: str, status: str) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(
                update(Run).where(Run.run_uuid == UUID(run_id)).values(status=status)
            )
            await session.commit()

    async def status_of(run_id: str) -> str:
        async with get_sessionmaker()() as session:
            run = await fetch_one(session, Run, Run.run_uuid == UUID(run_id))
            assert run is not None
            return run.status

    first = await start_run(client, thread_id, "第一轮")
    await wait_status(client, first, TERMINAL)
    await set_status(first, "suspended")
    await asyncio.gather(
        settle.cancellation.settle(UUID(first)), settle.cancellation.settle(UUID(first))
    )
    assert await status_of(first) == "cancelled"
    cancelled = [e for e in await events_of(first) if e.type == "run.cancelled"]
    assert len(cancelled) == 1

    second = await start_run(client, thread_id, "第二轮")
    await wait_status(client, second, TERMINAL)
    await set_status(second, "running")
    await settle.cancellation.settle(UUID(second))
    assert await status_of(second) == "running"
    assert not [e for e in await events_of(second) if e.type == "run.cancelled"]
    await set_status(second, "succeeded")


async def test_cancelling_a_queued_run_settles_it_right_away(client_factory) -> None:
    from sqlalchemy import update

    parent = TurnModel(scripts=[[AIMessageChunk(content="好的")]])
    client, _ = await client_factory(parent, TurnModel(scripts=[]))
    thread_id = await setup_thread(client)
    run_id = await start_run(client, thread_id, "第一轮")
    await wait_status(client, run_id, TERMINAL)
    async with get_sessionmaker()() as session:
        await session.execute(
            update(Run)
            .where(Run.run_uuid == UUID(run_id))
            .values(status="queued", owner=None, queued_at=datetime.now(UTC))
        )
        await session.commit()

    assert (await client.post(f"/v1/runs/{run_id}/cancel")).status_code == 200

    async with get_sessionmaker()() as session:
        run = await fetch_one(session, Run, Run.run_uuid == UUID(run_id))
        assert run is not None and run.status == "cancelled"
    assert [e.type for e in await events_of(run_id)].count("run.cancelled") == 1
