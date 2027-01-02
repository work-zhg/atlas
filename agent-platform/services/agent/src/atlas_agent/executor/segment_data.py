from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import SOURCE_LOCALE
from atlas_engine.contracts.spec import AgentSpec

if TYPE_CHECKING:
    from atlas_engine.contracts.calls import CallRecord
    from atlas_engine.contracts.events import TraceEvent
    from atlas_engine.contracts.ledger import Blocks, Entry, Opening

    from ..capability import SegmentPool
    from ..db.models import Thread
    from ..providers.knowledge import TurnKnowledge
    from .run_models import RunModels


@dataclass(frozen=True)
class Segment:
    spec: AgentSpec
    thread: Thread
    agent_version_id: UUID | None = None
    entries: list[Entry] = field(default_factory=list)
    calls: list[CallRecord] = field(default_factory=list)
    opening: Opening | None = None
    question: Blocks = field(default_factory=list)
    input_content: Blocks = field(default_factory=list)
    input_at: datetime | None = None
    history_upto: datetime | None = None
    resume: bool = False
    start_seq: int = 0
    base_depth: int = 0
    takeover: str | None = None
    published: tuple[TraceEvent, ...] = ()
    cli_session_id: str | None = None
    cli_bridge_instance: str | None = None
    cli_acked_seq: int = 0
    waiting_on: dict[str, Any] = field(default_factory=dict)
    decisions: dict[str, Any] = field(default_factory=dict)
    run_state: dict[str, Any] = field(default_factory=dict)
    approval_mode: str | None = None
    compact_count: int = 0
    models: RunModels | None = None
    knowledge: TurnKnowledge | None = None
    loaded: dict[str, Any] | None = None
    pool: SegmentPool | None = None
    locale: str = SOURCE_LOCALE
    timezone: str | None = None

    @property
    def thread_id(self) -> UUID:
        return self.thread.thread_uuid

    @property
    def undecided(self) -> list[str]:
        return [
            token
            for wait in self.waiting_on.values()
            if wait.get("reason") == "approval"
            and (token := str(wait["token"])) not in self.decisions
        ]

    @property
    def last_entry(self) -> int:
        return self.entries[-1].seq if self.entries else 0


def attached_services(segment: Segment, by_skill: Mapping[str, str]) -> tuple[str, ...]:
    own = segment.thread.platform_services or ()
    brought = (by_skill[ref.slug] for ref in segment.spec.skills if ref.slug in by_skill)
    selectable = segment.pool.services if segment.pool is not None else ()
    return tuple(dict.fromkeys((*own, *brought, *selectable)))
