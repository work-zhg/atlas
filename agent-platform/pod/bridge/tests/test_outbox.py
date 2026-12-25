from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from atlas_bridge.testing.harness import until
from atlas_bridge.upstream.outbox import Outbox
from atlas_host import AgentUpdateParams, SessionEndedParams
from atlas_jsonrpc import ChannelClosed


class Sink:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.broken = False
        self.gate: asyncio.Event | None = None

    async def send_text(self, text: str) -> None:
        if self.gate is not None:
            await self.gate.wait()
        if self.broken:
            raise ChannelClosed("gone")
        self.sent.append(json.loads(text))


def update(outbox: Outbox, text: str = "x") -> int:
    return outbox.put_notification(
        "agent.update",
        lambda seq: AgentUpdateParams(seq=seq, origin="stray", update={"t": text}),
        kind="data",
    )


@pytest.fixture
async def outbox() -> Any:
    box = Outbox()
    pump = asyncio.create_task(box.pump())
    yield box
    pump.cancel()


async def test_seq_is_contiguous_and_messages_are_ready_to_send(outbox: Outbox) -> None:
    assert [update(outbox) for _ in range(3)] == [1, 2, 3]
    ended = outbox.put_notification(
        "session.ended", lambda seq: SessionEndedParams(seq=seq, cause="x"), kind="control"
    )
    assert ended == 4 and outbox.last_seq == 4
    sink = Sink()
    outbox.bind(sink)
    await asyncio.sleep(0.01)
    assert sink.sent == []
    outbox.release(sink)
    await until(lambda: len(sink.sent) == 4)
    assert [m["params"]["seq"] for m in sink.sent] == [1, 2, 3, 4]
    assert sink.sent[0] == {
        "jsonrpc": "2.0",
        "method": "agent.update",
        "params": {"seq": 1, "origin": "stray", "update": {"t": "x"}},
    }


async def test_response_is_sent_after_everything_put_before_it(outbox: Outbox) -> None:
    sink = Sink()
    sink.gate = asyncio.Event()
    outbox.bind(sink)
    outbox.release(sink)
    update(outbox, "replay-1")
    update(outbox, "replay-2")
    outbox.put_response(sink, '{"jsonrpc":"2.0","id":1,"result":{}}')
    sink.gate.set()
    await until(lambda: len(sink.sent) == 3)
    assert [m.get("id") for m in sink.sent] == [None, None, 1]


async def test_ack_releases_retained_entries(outbox: Outbox) -> None:
    for _ in range(5):
        update(outbox)
    assert outbox.retained == 5
    outbox.ack(3)
    assert outbox.retained == 2 and outbox.acked == 3
    outbox.ack(2)
    assert outbox.acked == 3
    outbox.ack(99)
    assert outbox.acked == 5 and outbox.retained == 0


async def test_unsent_messages_wait_for_the_next_connection(outbox: Outbox) -> None:
    first = Sink()
    outbox.bind(first)
    outbox.release(first)
    update(outbox)
    await until(lambda: len(first.sent) == 1)
    first.broken = True
    update(outbox)
    await until(lambda: outbox.conn is None)
    update(outbox)
    second = Sink()
    outbox.bind(second)
    outbox.release(second)
    await until(lambda: len(second.sent) == 2)
    assert [m["params"]["seq"] for m in second.sent] == [2, 3]


async def test_response_for_an_old_connection_is_dropped(outbox: Outbox) -> None:
    old, new = Sink(), Sink()
    outbox.put_response(old, '{"jsonrpc":"2.0","id":1,"result":{}}')
    update(outbox)
    outbox.bind(new)
    outbox.release(new)
    await until(lambda: len(new.sent) == 1)
    await asyncio.sleep(0)
    assert new.sent[0]["method"] == "agent.update" and old.sent == []


async def test_drained(outbox: Outbox) -> None:
    sink = Sink()
    outbox.bind(sink)
    outbox.release(sink)
    update(outbox)
    await asyncio.wait_for(outbox.drained(), 1)
    assert len(sink.sent) == 1


async def test_attach_resends_everything_after_last_seq_behind_the_response(outbox: Outbox) -> None:
    first = Sink()
    outbox.bind(first)
    outbox.release(first)
    for _ in range(5):
        update(outbox)
    await until(lambda: len(first.sent) == 5)
    outbox.bind(None)
    update(outbox)

    second = Sink()
    outbox.bind(second)
    resend_from, gaps = outbox.resend_plan(2)
    assert (resend_from, gaps) == (3, [])
    outbox.rewind(second, '{"jsonrpc":"2.0","id":7,"result":{"resendFrom":3}}')
    update(outbox)
    await until(lambda: len(second.sent) == 6)
    assert second.sent[0]["id"] == 7
    assert [m["params"]["seq"] for m in second.sent[1:]] == [3, 4, 5, 6, 7]
    assert outbox.retained == 5


async def test_an_unanswered_request_is_resent_even_after_it_was_acked(outbox: Outbox) -> None:
    from atlas_host import ToolCallParams

    first = Sink()
    outbox.bind(first)
    outbox.release(first)
    update(outbox)
    outbox.put_request(
        "tool.call",
        lambda seq: ToolCallParams(seq=seq, turn_id="t1", name="request_takeover", call_id="c1"),
        request_id=9,
    )
    update(outbox)
    await until(lambda: len(first.sent) == 3)
    outbox.ack(3)
    assert outbox.retained == 0
    outbox.bind(None)

    second = Sink()
    outbox.bind(second)
    assert outbox.resend_plan(3) == (4, [])
    outbox.rewind(second, '{"jsonrpc":"2.0","id":1,"result":{}}')
    await until(lambda: len(second.sent) == 2)
    assert second.sent[1]["id"] == 9 and second.sent[1]["params"]["seq"] == 2
    outbox.answered(9)
    third = Sink()
    outbox.bind(third)
    outbox.rewind(third, '{"jsonrpc":"2.0","id":2,"result":{}}')
    await until(lambda: len(third.sent) == 1)
    await asyncio.sleep(0.01)
    assert len(third.sent) == 1 and outbox.bytes_held == 0


async def test_a_request_answered_before_the_ack_is_released_by_the_ack(outbox: Outbox) -> None:
    from atlas_host import ToolCallParams

    outbox.put_request(
        "tool.call",
        lambda seq: ToolCallParams(seq=seq, turn_id="t1", name="request_takeover", call_id="c1"),
        request_id=4,
    )
    outbox.answered(4)
    outbox.ack(1)
    assert outbox.retained == 0 and outbox.bytes_held == 0


async def test_disconnected_overflow_evicts_oldest_data_and_records_gaps() -> None:
    box = Outbox(max_bytes=600)
    update(box, "a" * 100)
    control = box.put_notification(
        "session.ended", lambda seq: SessionEndedParams(seq=seq, cause="x"), kind="control"
    )
    for _ in range(6):
        update(box, "b" * 100)
    assert box.bytes_held <= 600
    assert box.gaps and box.gaps[0][0] == 1
    retained = [e.seq for e in box._retained]
    assert control in retained
    resend_from, gaps = box.resend_plan(0)
    assert gaps == box.gaps and resend_from == 2


async def test_connected_overflow_is_backpressure_not_eviction() -> None:
    clock = [0.0]
    box = Outbox(max_bytes=300, clock=lambda: clock[0])
    sink = Sink()
    sink.gate = asyncio.Event()
    box.bind(sink)
    box.release(sink)
    for _ in range(4):
        update(box, "c" * 100)
    assert box.gaps == [] and box.bytes_held > 300
    waiter = asyncio.create_task(box.wait_writable())
    await asyncio.sleep(0.01)
    assert not waiter.done()
    clock[0] = 31.0
    assert box.capacity.full_for() == 31.0
    box.ack(4)
    await asyncio.wait_for(waiter, 1)
    assert box.capacity.full_for() == 0.0
    sink.gate.set()


async def test_backpressure_is_released_by_a_disconnect() -> None:
    box = Outbox(max_bytes=300)
    sink = Sink()
    sink.gate = asyncio.Event()
    box.bind(sink)
    box.release(sink)
    for _ in range(4):
        update(box, "d" * 100)
    waiter = asyncio.create_task(box.wait_writable())
    await asyncio.sleep(0.01)
    box.bind(None)
    await asyncio.wait_for(waiter, 1)
    assert box.bytes_held <= 300 and box.gaps
