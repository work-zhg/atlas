from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import SOURCE_LOCALE
from atlas_engine.contracts.messages import StoredMessage
from atlas_engine.contracts.spec import AgentSpec

if TYPE_CHECKING:
    from atlas_engine.contracts.events import TraceEvent

    from ..capability import SegmentPool
    from ..db.models import Thread
    from ..providers.knowledge import TurnKnowledge
    from .run_models import RunModels


@dataclass(frozen=True)
class Segment:
    spec: AgentSpec
    input_content: Any
    thread: Thread
    question: Any = ""
    agent_version_id: UUID | None = None
    history: list[StoredMessage] = field(default_factory=list)
    summary: str | None = None
    history_upto: datetime | None = None
    start_seq: int = 0
    resume: bool = False
    prior_tokens: int = 0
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
    input_at: datetime | None = None
    compact_count: int = 0
    compaction_failures: int = 0
    models: RunModels | None = None
    knowledge: TurnKnowledge | None = None
    loaded: dict[str, Any] | None = None
    pool: SegmentPool | None = None
    locale: str = SOURCE_LOCALE
    timezone: str | None = None

    @property
    def thread_id(self) -> UUID:
        return self.thread.thread_uuid


def attached_services(segment: Segment, by_skill: Mapping[str, str]) -> tuple[str, ...]:
    own = segment.thread.platform_services or ()
    brought = (by_skill[ref.slug] for ref in segment.spec.skills if ref.slug in by_skill)
    selectable = segment.pool.services if segment.pool is not None else ()
    return tuple(dict.fromkeys((*own, *brought, *selectable)))
