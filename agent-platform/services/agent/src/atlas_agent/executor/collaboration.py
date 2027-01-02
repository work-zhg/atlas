from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from atlas_engine.contracts.ledger import Entry
from atlas_engine.runtime import Instruction, JudgePort, JudgeSetup
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..approval import RunApprovalGate
from ..db.models import Thread
from ..domain.run_executor import DispatchRun
from ..errors import CapabilityUnavailable
from ..i18n import t
from ..providers.llm.model_builder import ModelBuilder
from ..repositories.ledger import LedgerRepository
from ..services.model_access import ModelResolver
from ..services.subagent import SubAgentService
from ..settings import Settings
from ..stream.relay import EventRelay
from .segment_data import Segment

if TYPE_CHECKING:
    from atlas_engine.contracts import ApprovalGate, SubAgentSpawner

__all__ = ["Collaboration", "CollaborationContribution"]

logger = logging.getLogger(__name__)

_JUDGE_TOKENS = 2_048


@dataclass(frozen=True)
class CollaborationContribution:
    approvals: ApprovalGate
    judge: JudgePort | None
    spawner: SubAgentSpawner | None


class Collaboration:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        model_builder: ModelBuilder,
        dispatch_run: DispatchRun | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._build_model = model_builder
        self._dispatch_run = dispatch_run

    def contribute(
        self, segment: Segment, *, run_id: UUID, relay: EventRelay
    ) -> CollaborationContribution:
        return CollaborationContribution(
            approvals=RunApprovalGate(self._sessionmaker, run_id),
            judge=self._auto_judge(segment),
            spawner=self._subagent_spawner(segment, run_id=run_id, relay=relay),
        )

    def _subagent_spawner(
        self, segment: Segment, *, run_id: UUID, relay: EventRelay
    ) -> SubAgentSpawner | None:
        if not segment.spec.subagents or self._dispatch_run is None:
            return None
        if segment.agent_version_id is None:
            logger.warning("run %s 缺 agent_version_id，SubAgent 不启用", run_id)
            return None
        return SubAgentService(
            self._sessionmaker,
            self._settings,
            self._dispatch_run,
            relay,
            parent_run_id=run_id,
            parent_thread=segment.thread,
            parent_spec=segment.spec,
            agent_version_id=segment.agent_version_id,
        )

    def _auto_judge(self, segment: Segment) -> JudgePort | None:
        if "auto" not in segment.spec.approval.allowed_modes:
            return None
        thread = segment.thread

        async def setup() -> JudgeSetup | None:
            found = await ModelResolver(self._settings).for_purpose("approval_judge")
            if found is None:
                if not await ModelResolver.purpose_configured("approval_judge"):
                    return None
                raise CapabilityUnavailable(t("approval.judgeDown"))
            named = replace(found, endpoint=found.endpoint.for_session(thread.thread_uuid))
            async with self._sessionmaker() as session:
                instructions = await _judge_instructions(LedgerRepository(session), thread)
            return JudgeSetup(named.open(self._build_model, max_output=_JUDGE_TOKENS), instructions)

        return JudgePort(setup, timeout_s=self._settings.approval_judge_timeout_s)


async def _judge_instructions(ledger: LedgerRepository, thread: Thread) -> list[Instruction]:
    own = await ledger.user_inputs(thread.thread_uuid)
    root = thread.root_thread_uuid or thread.parent_thread_uuid
    if root is None:
        return _said("user", own)
    return [*_said("user", await ledger.user_inputs(root)), *_said("delegator", own)]


def _said(by: Literal["user", "delegator"], entries: Sequence[Entry]) -> list[Instruction]:
    return [Instruction(by, entry.text) for entry in entries if entry.text]
