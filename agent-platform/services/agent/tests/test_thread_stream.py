from __future__ import annotations

import asyncio
import json
from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import Settings, get_settings
from atlas_agent.stream.gate import StreamGate, StreamsBusy, affordable_streams
from atlas_engine.contracts.events import TraceEvent
from httpx import ASGITransport

from tests.fake_uc import AS_USER

from .fakes import text_model


def make_app(*, chunks: list[str] | None = None):
    app = create_app()
    model = text_model("".join(chunks or ["好"]), pieces=len(chunks or ["好"]))
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    return app


@pytest.fixture
async def client():
    transport = ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def setup_thread(c: httpx.AsyncClient) -> str:
    agent = await c.post(
        "/v1/agents",
        json={
            "slug": "plain",
            "name": "朴素",
            "spec": {"system_prompt": "你好", "model": {"model": "claude-sonnet-5"}},
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await c.post("/v1/threads", json={"agent_id": agent.json()["id"]})
    return thread.json()["id"]


async def run_once(c: httpx.AsyncClient, thread_id: str, text: str = "hi") -> str:
    rid = (
        await c.post(
            f"/v1/threads/{thread_id}/runs", json={"content": [{"type": "text", "text": text}]}
        )
    ).json()["run_id"]
    deadline = asyncio.get_running_loop().time() + 20
    while asyncio.get_running_loop().time() < deadline:
        body = (await c.get(f"/v1/runs/{rid}")).json()
        if body["status"] in {"succeeded", "failed", "cancelled", "interrupted"}:
            return rid
        await asyncio.sleep(0.05)
    raise AssertionError("run 超时")


def parse_sse(text: str) -> list[tuple[str, str, dict]]:
    out: list[tuple[str, str, dict]] = []
    for block in text.split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        eid = etype = ""
        data = "{}"
        for line in block.splitlines():
            if line.startswith("id: "):
                eid = line[4:]
            elif line.startswith("event: "):
                etype = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        out.append((eid, etype, json.loads(data)))
    return out


async def read_stream(
    thread_id: str,
    *,
    after_seq: int | None,
    seconds: float = 1.5,
    settings: Settings | None = None,
) -> tuple[list[TraceEvent], bool]:
    from atlas_agent.redisx import make_redis
    from atlas_agent.services.thread_stream import ThreadStream
    from atlas_agent.stream.gate import StreamGate
    from atlas_agent.stream.relay import EventRelay

    conf = settings or get_settings()
    events: list[TraceEvent] = []
    finished = False
    redis = make_redis(conf)
    try:
        async with get_sessionmaker()() as session:
            stream = ThreadStream(session, EventRelay(redis), conf, StreamGate(10))
            gen = await stream.open(UUID(thread_id), after_seq=after_seq)
            try:
                async with asyncio.timeout(seconds):
                    async for frame in gen:
                        if frame.startswith(":"):
                            continue
                        events.append(_event_of(frame))
                    finished = True
            except (TimeoutError, asyncio.CancelledError):
                pass
            finally:
                await gen.aclose()
    finally:
        await redis.aclose()
    return events, finished


def _event_of(frame: str) -> TraceEvent:
    parsed = parse_sse(frame)
    assert len(parsed) == 1, frame
    eid, _etype, data = parsed[0]
    event = TraceEvent.model_validate(data)
    assert eid == str(event.thread_seq), f"id 写的不是 thread_seq：{eid} vs {event}"
    return event


async def iter_stream(thread_id: str, *, after_seq: int | None, seconds: float = 5.0):
    from atlas_agent.redisx import make_redis
    from atlas_agent.services.thread_stream import ThreadStream
    from atlas_agent.stream.gate import StreamGate
    from atlas_agent.stream.relay import EventRelay

    conf = get_settings()
    redis = make_redis(conf)
    try:
        async with get_sessionmaker()() as session:
            stream = ThreadStream(session, EventRelay(redis), conf, StreamGate(10))
            gen = await stream.open(UUID(thread_id), after_seq=after_seq)
            try:
                async with asyncio.timeout(seconds):
                    async for frame in gen:
                        if frame.startswith(":"):
                            continue
                        yield _event_of(frame)
            except (TimeoutError, asyncio.CancelledError):
                pass
            finally:
                await gen.aclose()
    finally:
        await redis.aclose()


async def test_thread_stream_replays_a_finished_run(client) -> None:
    tid = await setup_thread(client)
    await run_once(client, tid)

    events, _finished = await read_stream(tid, after_seq=None)

    types = [e.type for e in events]
    assert "run.started" in types
    assert "run.finished" in types


async def test_the_cursor_is_thread_seq_not_run_seq(client) -> None:
    tid = await setup_thread(client)
    await run_once(client, tid)

    events, _finished = await read_stream(tid, after_seq=None)

    assert events
    assert all(e.thread_seq > 0 for e in events)


async def test_terminal_event_does_not_close_the_thread_stream(client) -> None:
    tid = await setup_thread(client)
    await run_once(client, tid)

    events, finished = await read_stream(tid, after_seq=None, seconds=2.0)

    assert "run.finished" in [e.type for e in events]
    assert not finished, "会话流在终态事件后结束了 —— 它本该跟着会话一直活着"


async def test_404_is_json_not_an_empty_stream(client) -> None:
    missing = "11111111-2222-3333-4444-555555555555"
    r = await client.get(f"/v1/threads/{missing}/events")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


async def test_terminal_event_is_published_after_persist(client) -> None:
    tid = await setup_thread(client)
    rid = (
        await client.post(
            f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "hi"}]}
        )
    ).json()["run_id"]

    saw_terminal = False
    async for event in iter_stream(tid, after_seq=0, seconds=10.0):
        if event.depth == 0 and event.type in {"run.finished", "run.failed", "run.cancelled"}:
            saw_terminal = True
            break
    assert saw_terminal, "没等到终止事件"

    run = (await client.get(f"/v1/runs/{rid}")).json()
    assert run["status"] == "succeeded", run
    assert run["last_seq"] > 0


async def test_resume_with_last_event_id_skips_delivered_events(client) -> None:
    tid = await setup_thread(client)
    await run_once(client, tid)

    first, _ = await read_stream(tid, after_seq=None)
    assert len(first) >= 2

    cut = first[1].thread_seq
    resumed, _ = await read_stream(tid, after_seq=cut)

    assert resumed, "重连后应补发剩余事件"
    assert all(e.thread_seq > cut for e in resumed), [e.thread_seq for e in resumed]


async def test_first_connect_is_capped() -> None:
    capped = get_settings().model_copy(update={"sse_thread_replay_events": 3})
    app = create_app()
    model = text_model("好")
    app.state.executor = build_executor(
        get_sessionmaker(), capped, model_builder=lambda *_a, **_k: model
    )

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        tid = await setup_thread(c)
        for _ in range(3):
            await run_once(c, tid)

        full, _ = await read_stream(tid, after_seq=0)
        capped_events, _ = await read_stream(tid, after_seq=None, settings=capped)

    assert len(full) > 3, f"三轮应当产出多于 3 条归档事件，实际 {len(full)}"
    assert 0 < len(capped_events) <= 4, f"首连回放没有被限量：{len(capped_events)} 条"
    assert len(capped_events) < len(full)


async def test_explicit_after_seq_zero_means_from_the_beginning(client) -> None:
    tid = await setup_thread(client)
    await run_once(client, tid)

    events, _ = await read_stream(tid, after_seq=0)

    assert events
    assert events[0].thread_seq == 1, "显式 after_seq=0 应当从第一条开始"


async def test_replay_falls_back_to_the_archive_when_redis_is_gone(client) -> None:
    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import thread_stream_key

    tid = await setup_thread(client)
    await run_once(client, tid)

    redis = make_redis(get_settings())
    try:
        await redis.delete(thread_stream_key(UUID(tid)))
    finally:
        await redis.aclose()

    events, _ = await read_stream(tid, after_seq=0)

    types = [e.type for e in events]
    assert "run.started" in types, "Redis 没了之后应从归档回放"
    assert "run.finished" in types


async def _two_frames():
    yield "a"
    yield "b"


def test_the_gate_refuses_beyond_the_limit() -> None:
    gate = StreamGate(2)
    slots = [gate.enter(), gate.enter()]
    with pytest.raises(StreamsBusy):
        gate.enter()
    slots[0].release()
    slots[0].release()
    assert gate.active == 1, "同一个名额还两次只算一次"
    gate.enter()


async def test_the_gate_releases_when_the_stream_ends() -> None:
    gate = StreamGate(1)
    wrapped = gate.guard(gate.enter(), _two_frames())
    with pytest.raises(StreamsBusy):
        gate.enter()
    assert [item async for item in wrapped] == ["a", "b"]
    assert gate.active == 0, "迭代结束应释放"


async def test_the_gate_releases_on_client_disconnect() -> None:
    gate = StreamGate(1)
    wrapped = gate.guard(gate.enter(), _two_frames())
    assert await anext(wrapped) == "a"
    assert gate.active == 1
    await wrapped.aclose()
    assert gate.active == 0, "断开后槽位没释放 —— 会一路泄漏到 503"


async def test_the_gate_releases_when_the_stream_never_starts() -> None:
    gate = StreamGate(1)
    wrapped = gate.guard(gate.enter(), _two_frames())
    assert gate.active == 1
    del wrapped
    assert gate.active == 0


def test_the_limit_shrinks_to_what_the_process_can_open(monkeypatch) -> None:
    monkeypatch.setattr("resource.getrlimit", lambda _: (1024, 1024))
    assert affordable_streams(600) == 320
    assert affordable_streams(200) == 200
    monkeypatch.setattr("resource.getrlimit", lambda _: (65536, 65536))
    assert affordable_streams(600) == 600


async def test_a_full_gate_answers_503_before_the_stream_starts() -> None:
    app = make_app()
    app.state.stream_gate = StreamGate(0)
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        thread_id = await setup_thread(c)
        resp = await c.get(f"/v1/threads/{thread_id}/events")
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "5"
    assert resp.json()["code"] == "STREAMS_BUSY"


async def test_streams_opened_at_the_same_time_cannot_all_slip_past_the_limit() -> None:
    app = make_app()
    app.state.stream_gate = gate = StreamGate(1)
    held = gate.enter()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        thread_id = await setup_thread(c)
        answers = await asyncio.gather(
            *(c.get(f"/v1/threads/{thread_id}/events") for _ in range(3))
        )
    assert [r.status_code for r in answers] == [503, 503, 503]
    held.release()
    assert gate.active == 0


def test_a_draining_gate_lets_nobody_in() -> None:
    gate = StreamGate(1)
    gate.drain()
    with pytest.raises(StreamsBusy):
        gate.enter()


async def test_replay_from_redis_reads_in_pages_and_misses_nothing() -> None:
    from datetime import UTC, datetime
    from uuid import uuid4

    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import EventRelay, thread_seq_key, thread_stream_key
    from atlas_engine.contracts.events import EventFactory, EventType

    thread_id, run_id = uuid4(), uuid4()
    redis = make_redis(get_settings())
    try:
        relay = EventRelay(redis)
        factory = EventFactory(run_id, lambda: datetime.now(UTC))
        for _ in range(1203):
            await relay.publish(
                factory.make(EventType.MESSAGE_DELTA, {"text": "x"}), thread_id=thread_id
            )

        seen: list[int] = []
        tail = relay.tail_thread(thread_id, after_seq=600, block_ms=10)
        async for event in tail:
            if event is None:
                break
            seen.append(event.thread_seq)
        await tail.aclose()
        assert seen == list(range(601, 1204))
    finally:
        await redis.delete(thread_stream_key(thread_id), thread_seq_key(thread_id))
        await redis.aclose()
