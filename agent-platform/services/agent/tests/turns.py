from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import TraceEvent
from atlas_engine.contracts.journal import MemoryJournal
from atlas_engine.contracts.ledger import Entry
from atlas_engine.contracts.model import user_says
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.runtime import Capabilities, TurnBuilder, TurnDriver, TurnStart

__all__ = ["run_agent"]


@dataclass(frozen=True)
class _Segment:
    spec: AgentSpec
    start_seq: int = 0
    base_depth: int = 0
    approval_mode: str | None = None
    undecided: tuple[str, ...] = ()


async def run_agent(
    spec: AgentSpec,
    model: Any,
    *,
    run_id: UUID,
    input_content: Any,
    before: Sequence[Entry] = (),
    state: Mapping[str, Any] | None = None,
    base_depth: int = 0,
    start_seq: int = 0,
    approval_mode: Any = None,
    journal: MemoryJournal | None = None,
    **capabilities: Any,
) -> AsyncIterator[TraceEvent]:
    kept = journal or MemoryJournal(before)
    kept._append([replace(user_says(input_content), run_id=str(run_id))])
    start = TurnStart(
        str(run_id),
        list(kept.entries),
        state=state or {},
        version="v1",
        approval_mode=approval_mode,
    )
    loop = TurnBuilder().build(spec, Capabilities(model, **capabilities), start, kept)
    driver = TurnDriver(run_id, cancel_poll_s=0.01)
    yield driver.begin(_Segment(spec, start_seq, base_depth, approval_mode))
    async for event in driver.run(loop):
        yield event
