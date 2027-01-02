from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import Message, Run, RunEvent
from atlas_agent.db.session import fetch_one, get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.executor.continuation import TakeoverRecovery, Unfinished
from atlas_agent.executor.scheduling import RunWorker
from atlas_agent.executor.segment_data import Segment
from atlas_agent.redisx import shared_events_redis
from atlas_agent.repositories.call import CallRepository
from atlas_agent.repositories.cli_session import CliSessionRepository
from atlas_agent.repositories.event_archive import EventArchive
from atlas_agent.repositories.ledger import LedgerRepository
from atlas_agent.repositories.run import LeaseLost, RunRepository
from atlas_agent.repositories.run_queue import RunQueue, Taken, TakeoverReason
from atlas_agent.repositories.run_record import RunRecordRepository
from atlas_agent.settings import get_settings
from atlas_agent.stream.relay import EventRelay
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.calls import CallRecord, ToolCall
from atlas_engine.contracts.events import EventFactory, EventType
from atlas_engine.contracts.journal import Started
from atlas_engine.contracts.ledger import Entry
from atlas_engine.contracts.model import ModelRequest
from atlas_jobs import JobContext, NoParams
from httpx import ASGITransport
from sqlalchemy import select, update

from tests.fake_uc import AS_USER
from tests.fakes import results_of, says

from .fakes import TurnModel, tool_call_chunk

SPEC = {
    "system_prompt": "p",
    "model": {"model": "claude-opus-5"},
    "tool_names": ["write_todos"],
}


CLI_SPEC = {
    "kind": "cli",
    "model": {"model": "claude-opus-5"},
    "cli": {"cli_type": "claude-code"},
}


def _told(*told: tuple[EventType, dict[str, Any]]) -> list[Any]:
    events = EventFactory(uuid4(), lambda: datetime.now(UTC))
    return [events.make(kind, data) for kind, data in told]


def test_what_was_on_the_page_but_not_in_the_ledger_is_taken_back() -> None:
    lost = _told(
        (EventType.THINKING_DELTA, {"text": "想", "block": 1}),
        (EventType.THINKING_COMPLETED, {"block": 1, "duration_ms": 10}),
        (EventType.MESSAGE_DELTA, {"text": "半句"}),
        (EventType.MESSAGE_DELTA, {"text": "话"}),
        (EventType.TOOL_STARTED, {"call_id": "a"}),
    )
    left = Unfinished.of(lost, 0)
    assert (left.chars, left.thinking, left.calls) == (3, 1, ["a"])


def test_words_already_taken_back_are_not_taken_back_twice() -> None:
    lost = _told(
        (EventType.MESSAGE_DELTA, {"text": "说到一半断了"}),
        (EventType.MESSAGE_RETRACTED, {"thinking_from": 0}),
        (EventType.MESSAGE_DELTA, {"text": "重说"}),
    )
    assert Unfinished.of(lost, 0).chars == 2


async def test_take_renew_fence_and_takeover() -> None:
    run_id = await _bare_queued_run()
    lease = 30.0
    sm = get_sessionmaker()

    async with sm() as s:
        assert await RunQueue(s).take(run_id, owner="A", lease_s=lease) == Taken(None)
        await s.commit()
    run = await _run(run_id)
    assert run.queued_at is None, "抢到时清掉排队时刻"
    async with sm() as s:
        assert await RunQueue(s).take(run_id, owner="B", lease_s=lease) is None
        await s.commit()

    await _expire(run_id)
    async with sm() as s:
        taken = await RunQueue(s).take(run_id, owner="B", lease_s=lease)
        assert taken == Taken(TakeoverReason.EXPIRED)
        await s.commit()
    async with sm() as s:
        assert await RunQueue(s).renew([run_id], owner="A", lease_s=lease) == set(), (
            "被接管后旧实例续不上"
        )
        with pytest.raises(LeaseLost):
            await RunRecordRepository(s).checkpoint(run_id, owner="A", last_seq=5)
        await s.rollback()
    async with sm() as s:
        queue = RunQueue(s)
        assert await queue.renew([run_id], owner="B", lease_s=lease) == {run_id}
        assert await queue.release(run_id, owner="B")
        await s.commit()
    async with sm() as s:
        assert await RunQueue(s).take(run_id, owner="C", lease_s=lease) == Taken(
            TakeoverReason.HANDOFF
        )
        await s.commit()
    async with sm() as s:
        run = await RunRepository(s).get(run_id)
        assert run is not None and run.owner == "C" and run.takeovers == 2


async def test_two_instances_taking_the_same_run_only_one_wins() -> None:
    run_id = await _bare_queued_run()
    sm = get_sessionmaker()

    async def take(owner: str) -> Taken | None:
        async with sm() as s:
            taken = await RunQueue(s).take(run_id, owner=owner, lease_s=30.0)
            await s.commit()
            return taken

    results = await asyncio.gather(*(take(f"i{n}") for n in range(5)))
    assert sum(r is not None for r in results) == 1, results


async def test_candidates_skip_fresh_queued_and_page_by_id() -> None:
    fresh = await _bare_queued_run(queued_at=datetime.now(UTC))
    stale = await _bare_queued_run(queued_at=datetime.now(UTC) - timedelta(seconds=30))
    expired = await _bare_queued_run()
    handed = await _bare_queued_run()
    held = await _bare_queued_run()
    sm = get_sessionmaker()
    async with sm() as s:
        queue = RunQueue(s)
        for run_id in (expired, handed, held):
            assert await queue.take(run_id, owner="A", lease_s=30.0)
        assert await queue.release(handed, owner="A")
        await s.commit()
    await _expire(expired)

    async with sm() as s:
        queue = RunQueue(s)
        first = await queue.candidates(after_id=0, limit=2, queued_for_s=5.0)
        rest = await queue.candidates(after_id=first[-1].id, limit=2, queued_for_s=5.0)
        tail = await queue.candidates(after_id=rest[-1].id, limit=2, queued_for_s=5.0)
    assert [c.run_uuid for c in first + rest] == [stale, expired, handed]
    assert tail == []
    assert fresh not in {c.run_uuid for c in first + rest}
    assert held not in {c.run_uuid for c in first + rest}


class HangingModel(TurnModel):
    def __init__(self, scripts: Any = (), *, hang_from: int = 2) -> None:
        super().__init__(scripts)
        self._hang_from = hang_from

    async def speak(self, request: Any) -> AsyncIterator[Any]:
        if self.call_count + 1 >= self._hang_from:
            await asyncio.Event().wait()
        async for chunk in super().speak(request):
            yield chunk


SEEN: list[ModelRequest] = []


class RecordingModel(TurnModel):
    async def speak(self, request: Any) -> AsyncIterator[Any]:
        SEEN.append(request)
        async for chunk in super().speak(request):
            yield chunk


@pytest.fixture
async def executors() -> AsyncIterator[list[RunWorker]]:
    made: list[RunWorker] = []
    yield made
    for ex in made:
        await ex.shutdown()


def _executor(made: list[RunWorker], name: str, builder: Any, **overrides: Any) -> RunWorker:
    settings = get_settings().model_copy(update=overrides) if overrides else get_settings()
    ex = build_executor(get_sessionmaker(), settings, model_builder=builder, instance=name)
    made.append(ex)
    return ex


async def test_expired_lease_is_taken_over_from_the_last_checkpoint(
    executors: list[RunWorker],
) -> None:
    a = _executor(
        executors,
        "instance-a",
        lambda *_a, **_k: HangingModel(
            scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', "c1")], []]
        ),
    )
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _messages_of(run_id), lambda rows: "results" in _spoken(rows))
        _kill(a, run_id)
        await _expire(run_id)

        SEEN.clear()
        b = _executor(
            executors,
            "instance-b",
            lambda *_a, **_k: RecordingModel(scripts=[[says("接着办完了")]]),
        )
        await _recover(b)
        run = await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")

    assert run.takeovers == 1 and run.owner == "instance-b"
    rows = await _messages_of(run_id)
    assert _spoken(rows) == ["user", "reply", "results", "reply"], "做过的步骤被重做或丢失"
    assert "c1" in results_of(SEEN[0])
    resumed = await _archived(run_id, EventType.RUN_RESUMED)
    assert resumed and resumed[0].data["reason"] == "expired"
    seqs = [e.seq for e in await _archived(run_id)]
    assert len(seqs) == len(set(seqs)), "接管后 run 内序号重号"


async def _left_halfway(run_id: UUID, name: str, args: dict[str, Any], **about: Any) -> None:
    async with get_sessionmaker()() as s:
        run = await RunRepository(s).get(run_id)
        assert run is not None
        block = {"type": "tool_use", "id": "c9", "name": name, "input": args}
        await LedgerRepository(s).append(
            run.thread_uuid,
            [Entry(EntryKind.REPLY, [block], protocol="anthropic", model="fake")],
            run_id=run_id,
        )
        calls = CallRepository(s)
        await calls.open(run_id, run.thread_uuid, [CallRecord(ToolCall("c9", name, args), **about)])
        await calls.progress(run_id, [Started("c9")], [])
        await s.commit()


async def test_a_change_that_was_under_way_is_reported_as_unknown_not_redone(
    executors: list[RunWorker],
) -> None:
    a = _executor(executors, "instance-a", lambda *_a, **_k: HangingModel(hang_from=1))
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _run(run_id), lambda r: r.status == "running")
        await _killed(a, run_id)
        await _left_halfway(run_id, "mail__send", {"to": "张三"}, changes=True)
        await _expire(run_id)

        SEEN.clear()
        b = _executor(
            executors,
            "instance-b",
            lambda *_a, **_k: RecordingModel(scripts=[[says("我先检查一下")]]),
        )
        await _recover(b)
        await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")

    assert "不知道" in results_of(SEEN[0])["c9"]
    [stored] = await _results(run_id)
    assert stored["outcome"] == "unknown" and stored["is_error"]


async def test_something_that_can_be_repeated_is_done_again_under_the_same_number(
    executors: list[RunWorker],
) -> None:
    a = _executor(executors, "instance-a", lambda *_a, **_k: HangingModel(hang_from=1))
    todos = [{"content": "接着做", "status": "pending", "activeForm": "正在接着做"}]
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _run(run_id), lambda r: r.status == "running")
        await _killed(a, run_id)
        await _left_halfway(run_id, "write_todos", {"todos": todos})
        await _expire(run_id)

        SEEN.clear()
        b = _executor(
            executors,
            "instance-b",
            lambda *_a, **_k: RecordingModel(scripts=[[says("继续")]]),
        )
        await _recover(b)
        await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")

    assert "接着做" in results_of(SEEN[0])["c9"]
    [stored] = await _results(run_id)
    assert stored["tool_use_id"] == "c9" and stored["outcome"] == "done"


class ScriptedCli:
    def __init__(self, *script: tuple[EventType, dict[str, Any], int | None]) -> None:
        self.script = script
        self.segments: list[Segment] = []

    async def run_turn(self, segment: Segment, *, run_id: UUID, **_: Any) -> AsyncGenerator[Any]:
        self.segments.append(segment)
        events = EventFactory(run_id, lambda: datetime.now(UTC), start_seq=segment.start_seq)
        for kind, data, source_seq in self.script:
            yield events.make(kind, data).received_at(source_seq)
        await asyncio.Event().wait()


def _delta(text: str, source_seq: int) -> tuple[EventType, dict[str, Any], int]:
    return EventType.MESSAGE_DELTA, {"text": text, "block": 0}, source_seq


async def _said(run_id: UUID) -> list[str]:
    async with get_sessionmaker()() as s:
        run = await RunRepository(s).get(run_id)
        assert run is not None
        relay = EventRelay(shared_events_redis())
        events = await relay.run_events_after(run.thread_uuid, run_id, after_seq=0)
    return [e.data["text"] for e in events if e.type is EventType.MESSAGE_DELTA]


async def test_each_successor_of_a_cli_run_gets_everything_published_so_far(
    executors: list[RunWorker],
) -> None:
    def instance(name: str, *script: Any) -> tuple[RunWorker, ScriptedCli]:
        cli = ScriptedCli(*script)
        settings = get_settings()
        executors.append(
            build_executor(get_sessionmaker(), settings, cli_runtime=cli, instance=name)
        )
        return executors[-1], cli

    a, _ = instance("instance-a", (EventType.RUN_STARTED, {}, None), _delta("第一", 7))
    async with _client(a) as client:
        run_id = await _start(client, CLI_SPEC)
        await _until(lambda: _said(run_id), lambda said: said == ["第一"])
        async with get_sessionmaker()() as s:
            run = await RunRepository(s).get(run_id)
            assert run is not None
            await CliSessionRepository(s).save_progress(
                run.thread_uuid, instance="bridge-1", acked_seq=3
            )
            await s.commit()
        _kill(a, run_id)
        await _expire(run_id)

        b, second = instance("instance-b", _delta("第二", 9))
        await _recover(b)
        await _until(lambda: _said(run_id), lambda said: said == ["第一", "第二"])
        _kill(b, run_id)
        await _expire(run_id)

        c, third = instance(
            "instance-c",
            (EventType.MESSAGE_COMPLETED, {"content": [{"type": "text", "text": "完"}]}, None),
            (EventType.RUN_FINISHED, {"total_tokens": 0, "text_len": 1}, None),
        )
        await _recover(c)
        await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")

    [to_b], [to_c] = second.segments, third.segments
    assert (to_b.cli_bridge_instance, to_b.cli_acked_seq) == ("bridge-1", 7)
    assert [e.type for e in to_b.published] == [EventType.RUN_STARTED, EventType.MESSAGE_DELTA]
    assert to_c.cli_acked_seq == 9
    assert [e.data["text"] for e in to_c.published if e.type is EventType.MESSAGE_DELTA] == [
        "第一",
        "第二",
    ], "第二次接管也要拿到第一个实例说过的"
    resumed = await _archived(run_id, EventType.RUN_RESUMED)
    assert [e.data["discard_chars"] for e in resumed] == [0, 0], "CLI 接着说，说过的不作废"


async def test_a_segment_that_already_ended_leaves_nothing_to_carry_over() -> None:
    f = EventFactory(uuid4(), lambda: datetime.now(UTC))
    said = [
        f.make(EventType.RUN_STARTED, {}),
        f.make(EventType.MESSAGE_DELTA, {"text": "等你批准", "block": 0}),
    ]
    ended = f.make(EventType.RUN_SUSPENDED, {"waiting_on": []})

    async def published(events: list[Any]) -> int:
        async with get_sessionmaker()() as s:
            archive = EventArchive(s)
            stamped = [e.stamped(e.seq) for e in events]
            await archive.archive_events(stamped, thread_id=uuid4())
            return len(await TakeoverRecovery._published(archive, events[0].run_id))

    assert await published(said) == 2
    assert await published([*said, ended]) == 0


async def test_drain_hands_the_run_to_another_instance(
    executors: list[RunWorker],
) -> None:
    a = _executor(
        executors,
        "instance-a",
        lambda *_a, **_k: HangingModel(
            scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', "c1")], []]
        ),
        drain_timeout_s=0.5,
    )
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _messages_of(run_id), lambda rows: "results" in _spoken(rows))
        await a.drain()

        handed = await _run(run_id)
        assert handed.status == "running" and handed.owner is None, "交接后状态不变、租约清空"

        b = _executor(
            executors,
            "instance-b",
            lambda *_a, **_k: TurnModel(scripts=[[says("接着办完了")]]),
        )
        await _recover(b)
        run = await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")
    assert run.owner == "instance-b"
    resumed = await _archived(run_id, EventType.RUN_RESUMED)
    assert resumed and resumed[0].data["reason"] == "handoff"


async def test_lost_lease_stops_local_execution_without_touching_the_run(
    executors: list[RunWorker],
) -> None:
    a = _executor(executors, "instance-a", lambda *_a, **_k: HangingModel(hang_from=1))
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _run(run_id), lambda r: r.status == "running")
        slot = a._slots[run_id]
        async with get_sessionmaker()() as s:
            await s.execute(update(Run).where(Run.run_uuid == run_id).values(owner="someone-else"))
            await s.commit()
        await a.renewer.execute(_ctx(), NoParams())
        assert slot.task is not None
        await asyncio.wait([slot.task], timeout=5)
        assert slot.task.done() and slot.lost

    run = await _run(run_id)
    assert run.status == "running" and run.owner == "someone-else", "旧实例碰了已被接管的 run"


async def test_lease_renewal_keeps_the_cancel_flag_of_a_running_run(
    executors: list[RunWorker], monkeypatch: pytest.MonkeyPatch
) -> None:
    a = _executor(executors, "instance-a", lambda *_a, **_k: HangingModel(hang_from=1))
    renewed: list[UUID] = []

    async def renew(_self: EventRelay, run_ids: Iterable[UUID]) -> None:
        renewed.extend(run_ids)

    monkeypatch.setattr(EventRelay, "renew_cancels", renew)
    async with _client(a) as client:
        run_id = await _start(client)
        await _until(lambda: _run(run_id), lambda r: r.status == "running")
        slot = a._slots[run_id]
        await a.renewer.execute(_ctx(), NoParams())
        assert run_id in renewed
        slot.stop_lost()
        assert slot.task is not None
        await asyncio.wait([slot.task], timeout=5)


async def test_a_full_instance_leaves_the_run_for_another_instances_recovery(
    executors: list[RunWorker],
) -> None:
    a = _executor(
        executors,
        "instance-a",
        lambda *_a, **_k: TurnModel(scripts=[[says("不该是我")]]),
        max_concurrent_runs=0,
    )
    async with _client(a) as client:
        run_id = await _start(client)
        queued = await _run(run_id)
        assert queued.status == "queued" and queued.owner is None and queued.queued_at

        patient = _executor(executors, "instance-b", lambda *_a, **_k: TurnModel(scripts=[]))
        await _recover(patient)
        assert (await _run(run_id)).status == "queued", "刚排队的不该被兜底任务抢"

        c = _executor(
            executors,
            "instance-c",
            lambda *_a, **_k: TurnModel(scripts=[[says("我来办")]]),
            run_recovery_queued_s=0.0,
        )
        await _recover(c)
        run = await _until(lambda: _run(run_id), lambda r: r.status == "succeeded")
    assert run.owner == "instance-c" and run.takeovers == 0


async def test_recovery_stops_taking_when_the_instance_is_full(
    executors: list[RunWorker],
) -> None:
    runs = [await _bare_queued_run() for _ in range(3)]
    b = _executor(
        executors, "instance-b", lambda *_a, **_k: TurnModel(scripts=[]), max_concurrent_runs=1
    )
    await _recover(b)
    states = [await _run(run_id) for run_id in runs]
    assert sum(r.owner == "instance-b" for r in states) == 1, [r.status for r in states]
    assert sum(r.status == "queued" for r in states) == 2


async def test_a_draining_instance_takes_nothing(executors: list[RunWorker]) -> None:
    a = _executor(
        executors, "instance-a", lambda *_a, **_k: TurnModel(scripts=[]), run_recovery_queued_s=0.0
    )
    await a.drain()
    run_id = await _bare_queued_run()
    await a.dispatch(run_id)
    await _recover(a)
    assert (await _run(run_id)).status == "queued"


async def test_api_role_runs_no_recovery() -> None:
    from atlas_agent.executor.compose import register_jobs
    from atlas_jobs import JobScheduler

    for role, expected in (
        ("all", {"agent.run_recovery", "agent.run_lease_renewer"}),
        ("api", {"agent.run_lease_renewer"}),
    ):
        settings = get_settings().model_copy(update={"server_role": role})
        worker = build_executor(get_sessionmaker(), settings, instance=f"{role}-1")
        jobs = JobScheduler()
        register_jobs(jobs, worker, settings)
        jobs.start()
        try:
            assert {m.type for m in jobs.metrics()} == expected
        finally:
            await jobs.stop()
        assert worker.has_free_slot() is (role != "api")


def _client(executor: RunWorker) -> httpx.AsyncClient:
    app = create_app()
    app.state.executor = executor
    return httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    )


async def _start(client: httpx.AsyncClient, spec: dict[str, Any] = SPEC) -> UUID:
    agent = await client.post(
        "/v1/agents", json={"slug": f"hs-{uuid4().hex[:6]}", "name": "横向", "spec": spec}
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"], "title": "t"})
    res = await client.post(
        f"/v1/threads/{thread.json()['id']}/runs",
        json={"content": [{"type": "text", "text": "记个待办"}]},
    )
    assert res.status_code == 202, res.text
    return UUID(res.json()["run_id"])


def _kill(executor: RunWorker, run_id: UUID) -> None:
    slot = executor._slots[run_id]
    slot.lost = True
    assert slot.task is not None
    slot.task.cancel()


async def _expire(run_id: UUID) -> None:
    async with get_sessionmaker()() as s:
        await s.execute(
            update(Run)
            .where(Run.run_uuid == run_id)
            .values(lease_until=datetime.now(UTC) - timedelta(minutes=1))
        )
        await s.commit()


async def _run(run_id: UUID) -> Run:
    async with get_sessionmaker()() as s:
        run = await fetch_one(s, Run, Run.run_uuid == run_id)
        assert run is not None
        return run


def _spoken(rows: list[Message]) -> list[str]:
    return [row.kind for row in rows if row.kind != EntryKind.NOTICE]


async def _results(run_id: UUID) -> list[dict[str, Any]]:
    rows = await _messages_of(run_id)
    return [block for row in rows if row.kind == EntryKind.RESULTS for block in row.content]


async def _killed(executor: RunWorker, run_id: UUID) -> None:
    task = executor._slots[run_id].task
    _kill(executor, run_id)
    assert task is not None
    await asyncio.wait([task], timeout=5)


async def _messages_of(run_id: UUID) -> list[Message]:
    async with get_sessionmaker()() as s:
        stmt = select(Message).where(Message.run_uuid == run_id).order_by(Message.seq)
        return list((await s.execute(stmt)).scalars())


async def _archived(run_id: UUID, kind: EventType | None = None) -> list[RunEvent]:
    async with get_sessionmaker()() as s:
        stmt = select(RunEvent).where(RunEvent.run_uuid == run_id).order_by(RunEvent.thread_seq)
        if kind is not None:
            stmt = stmt.where(RunEvent.type == kind.value)
        return list((await s.execute(stmt)).scalars())


async def _until(fetch: Any, ok: Any, *, timeout: float = 20.0) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout
    last = None
    while asyncio.get_running_loop().time() < deadline:
        last = await fetch()
        if ok(last):
            return last
        await asyncio.sleep(0.05)
    raise AssertionError(f"等不到期望状态，最后一次：{last!r}")


async def _bare_queued_run(*, queued_at: datetime | None = None) -> UUID:
    async with get_sessionmaker()() as s:
        run = Run(
            run_uuid=uuid4(),
            thread_uuid=uuid4(),
            agent_version_uuid=uuid4(),
            status="queued",
            queued_at=queued_at,
        )
        s.add(run)
        await s.commit()
        return run.run_uuid


def _ctx() -> JobContext:
    return JobContext(job_name="test", fired_at=datetime.now(UTC))


async def _recover(executor: RunWorker) -> None:
    await executor.recovery.execute(_ctx(), NoParams())
