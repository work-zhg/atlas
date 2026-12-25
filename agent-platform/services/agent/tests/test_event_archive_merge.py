from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from atlas_agent.repositories.event_archive import EventArchive
from atlas_engine.contracts.events import EventType, TraceEvent


class _Session:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    async def execute(self, _stmt: Any, rows: list[dict[str, Any]]) -> None:
        self.rows.extend(rows)


def _ev(
    run: UUID, n: int, type_: EventType, data: dict, *, depth: int = 0, tseq: int | None = None
):
    return TraceEvent(
        seq=n,
        thread_seq=n if tseq is None else tseq,
        run_id=run,
        ts=datetime.now(UTC),
        depth=depth,
        type=type_,
        data=data,
    )


async def _archive(events: list[TraceEvent]) -> list[tuple[int, str, str | None]]:
    session = _Session()
    await EventArchive(session).archive_events(events, thread_id=uuid4())  # type: ignore[arg-type]
    return [(r["thread_seq"], r["type"], r["data"].get("text")) for r in session.rows]


async def test_consecutive_deltas_of_a_block_become_one_row_at_the_first_position() -> None:
    run = uuid4()
    delta = EventType.MESSAGE_DELTA
    rows = await _archive(
        [
            _ev(run, 1, EventType.RUN_STARTED, {}),
            _ev(run, 2, delta, {"text": "我先", "block": 0}),
            _ev(run, 3, delta, {"text": "看看", "block": 0}),
            _ev(run, 4, EventType.TOOL_STARTED, {"call_id": "c1", "name": "ls"}),
            _ev(run, 5, delta, {"text": "结论", "block": 1}),
            _ev(run, 6, delta, {"text": "是 42", "block": 1}),
        ]
    )
    assert rows == [
        (1, "run.started", None),
        (2, "message.delta", "我先看看"),
        (4, "tool.started", None),
        (5, "message.delta", "结论是 42"),
    ]


async def test_only_adjacent_deltas_of_the_same_run_and_block_merge() -> None:
    run, child = uuid4(), uuid4()
    delta = EventType.MESSAGE_DELTA
    rows = await _archive(
        [
            _ev(run, 1, delta, {"text": "a", "block": 0}),
            _ev(child, 2, delta, {"text": "子", "block": 0}, depth=1),
            _ev(run, 3, delta, {"text": "b", "block": 0}),
            _ev(run, 4, EventType.USAGE_UPDATED, {}),
            _ev(run, 5, delta, {"text": "c", "block": 0}),
            _ev(run, 6, delta, {"text": "d", "block": 1}),
        ]
    )
    texts = [(seq, text) for seq, kind, text in rows if kind == "message.delta"]
    assert texts == [(1, "a"), (2, "子"), (3, "b"), (5, "c"), (6, "d")]


async def test_thinking_is_archived_per_block_and_unstamped_events_are_dropped() -> None:
    run = uuid4()
    think = EventType.THINKING_DELTA
    events = [
        _ev(run, 1, think, {"text": "先", "block": 0}),
        _ev(run, 2, think, {"text": "想想", "block": 0}),
        _ev(run, 3, EventType.THINKING_COMPLETED, {"block": 0, "duration_ms": 1200}),
        _ev(run, 4, EventType.MESSAGE_DELTA, {"text": "a", "block": 0}),
        _ev(run, 5, think, {"text": "再想", "block": 1}),
        _ev(run, 6, EventType.MESSAGE_DELTA, {"text": "没盖序号", "block": 0}, tseq=0),
    ]
    before = [dict(e.data) for e in events]
    assert await _archive(events) == [
        (1, "thinking.delta", "先想想"),
        (3, "thinking.completed", None),
        (4, "message.delta", "a"),
        (5, "thinking.delta", "再想"),
    ]
    assert [dict(e.data) for e in events] == before


async def test_a_very_long_thinking_block_is_capped_in_the_archive() -> None:
    from atlas_agent.repositories.event_archive import _MAX_ARCHIVED_THINKING

    run = uuid4()
    piece = "思" * 10_000
    events = [
        _ev(run, n, EventType.THINKING_DELTA, {"text": piece, "block": 0}) for n in range(1, 6)
    ]
    [(seq, kind, text)] = await _archive(events)
    assert (seq, kind) == (1, "thinking.delta")
    assert text.startswith(piece) and text.endswith("后面的没有保存）")
    assert len(text) < _MAX_ARCHIVED_THINKING + 40
