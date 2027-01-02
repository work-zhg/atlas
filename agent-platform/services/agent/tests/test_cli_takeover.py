from __future__ import annotations

import asyncio
import contextlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_agent.cli import link as link_mod
from atlas_agent.executor.continuation import TakeoverRecovery
from atlas_agent.stream.relay import StreamEntry
from atlas_bridge.testing.fake_agent import Script
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent

from tests.test_cli_runtime import Env, cli_env, prepared  # noqa: F401

ANSWER = "第 1 段第 2 段"


def _text(events: list[TraceEvent]) -> str:
    done = [e for e in events if e.type is EventType.MESSAGE_COMPLETED]
    content = done[-1].data["content"] if done else []
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


async def _collect(e: Env, segment: Any, run_id: UUID, out: list[TraceEvent]) -> None:
    turn = e.runtime.run_turn(
        segment,
        run_id=run_id,
        redis=None,
        relay=e.relay,
        journal=None,
        yielding=lambda: False,
    )
    async for event in turn:
        out.append(event)


async def _until(events: list[TraceEvent], kind: EventType, timeout: float = 10.0) -> None:
    async def wait() -> None:
        while not any(x.type is kind for x in events):
            await asyncio.sleep(0.02)

    await asyncio.wait_for(wait(), timeout)


async def _takeover(
    e: Env, decision: str = "approved"
) -> tuple[list[TraceEvent], list[TraceEvent]]:
    e.approvals.after_polls = 10_000
    run_id = uuid4()
    first: list[TraceEvent] = []
    old = asyncio.create_task(_collect(e, prepared(e.thread), run_id, first))
    await _until(first, EventType.APPROVAL_REQUIRED)
    old.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await old

    segment = prepared(
        e.thread,
        cli_session_id=e.sessions.remembered[-1][1],
        cli_bridge_instance=e.sessions.instance,
        cli_acked_seq=max(e.sessions.acked_seq, TakeoverRecovery.received_upto(first)),
        published=tuple(first),
    )
    segment.takeover = "expired"
    segment.start_seq = max(x.seq for x in first)
    second: list[TraceEvent] = []
    new = asyncio.create_task(_collect(e, segment, run_id, second))
    await asyncio.sleep(1.0)
    e.approvals.decision, e.approvals.after_polls = decision, 0
    await asyncio.wait_for(new, 20)
    return first, second


def _count(events: list[TraceEvent], kind: EventType, **where: Any) -> int:
    return sum(
        1 for x in events if x.type is kind and all(x.data.get(k) == v for k, v in where.items())
    )


async def test_the_answer_saved_after_a_takeover_keeps_what_was_said_before(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_mod, "_ACK_INTERVAL_S", 0.0)
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert _count(first, EventType.MESSAGE_DELTA) == 2
    assert second[-1].type is EventType.RUN_FINISHED
    assert _text(second) == ANSWER


async def test_events_published_before_a_takeover_are_not_published_again(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_mod, "_ACK_INTERVAL_S", 3600.0)
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert second[-1].type is EventType.RUN_FINISHED
    both = first + second
    assert _count(both, EventType.TOOL_STARTED, call_id="call-1") == 1
    assert _count(both, EventType.MESSAGE_DELTA) == 2
    assert _count(both, EventType.RUN_STARTED) == 1, (
        "再发一次开始，前端会把整段回答接在后面重复显示"
    )
    assert [x.seq for x in both] == list(range(1, len(both) + 1))


async def test_a_takeover_does_not_raise_the_same_approval_again(env: Any) -> None:
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert second[-1].type is EventType.RUN_FINISHED
    assert len(e.approvals.polls) == 1
    assert _count(first + second, EventType.APPROVAL_REQUIRED) == 1


async def test_a_rejection_after_a_takeover_is_reported_once(env: Any) -> None:
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e, "rejected")
    assert second[-1].type is EventType.RUN_FINISHED
    assert _count(first + second, EventType.TOOL_FAILED) == 1
    assert _count(second, EventType.TOOL_FAILED, result="用户拒绝了这次调用。") == 1


async def test_only_the_last_event_of_a_message_says_where_it_came_from(env: Any) -> None:
    e = await env(Script(ask_permission=True))
    events = await e.run()
    positions = [x.source_seq for x in events if x.source_seq is not None]
    assert positions == sorted(set(positions)) and positions
    ends = {EventType.MESSAGE_COMPLETED, EventType.USAGE_UPDATED, EventType.RUN_FINISHED}
    assert all(x.source_seq is None for x in events if x.type in ends), (
        "收尾没落库就被接管时要能重来"
    )


def test_the_source_position_travels_in_the_stream_but_not_to_clients() -> None:
    made = EventFactory(uuid4(), lambda: datetime.now(UTC)).make(
        EventType.MESSAGE_DELTA, {"text": "a", "block": 0}
    )
    fields = StreamEntry.of(made.received_at(7)).fields()
    parsed = StreamEntry.parse(fields, uuid4(), "1-0")
    assert parsed is not None and parsed.source_seq == 7
    assert "source_seq" not in json.loads(fields["payload"])
    assert "source_seq" not in made.received_at(7).to_sse()
    old = StreamEntry.parse(StreamEntry.of(made).fields(), uuid4(), "1-0")
    assert old is not None and old.source_seq is None
