from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.runtime import Instruction, JudgePort, JudgeSetup
from atlas_engine.runtime.translator import extract_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.executor.segment_data import Segment
from atlas_agent.i18n import t

from ..approval import RunApprovalGate
from ..db.models import Message, Thread
from ..domain.model_builder import ModelBuilder
from ..domain.references import ReferenceBlocks
from ..domain.run_executor import DispatchRun
from ..repositories.run import RunRepository
from ..services.model_access import ModelResolver
from ..settings import Settings
from ..stream.relay import EventRelay

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


@dataclass
class CollaborationContribution:
    approvals: Any
    judge: JudgePort | None
    spawner: Any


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

    def _subagent_spawner(self, segment: Segment, *, run_id: UUID, relay: EventRelay) -> Any:
        if not segment.spec.subagents or self._dispatch_run is None:
            return None
        if segment.agent_version_id is None:
            logger.warning("run %s 缺 agent_version_id，SubAgent 不启用", run_id)
            return None

        from ..services.subagent import SubAgentService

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
        settings = self._settings
        build_model = self._build_model
        sessionmaker = self._sessionmaker
        thread = segment.thread

        async def setup() -> JudgeSetup | None:
            found = await ModelResolver(settings).for_purpose("approval_judge")
            if found is None:
                if not await ModelResolver.purpose_configured("approval_judge"):
                    return None
                raise CapabilityUnavailable(t("approval.judgeDown"))
            model = build_model(
                ModelSpec(
                    model=found.model,
                    provider=found.provider,  # type: ignore[arg-type]
                    max_output_tokens=2048,
                ),
                base_url=found.endpoint.base_url,
                api_key=found.endpoint.api_key,
                headers=found.endpoint.for_session(thread.thread_uuid).headers,
            )
            async with sessionmaker() as session:
                instructions = await _judge_instructions(RunRepository(session), thread)
            return JudgeSetup(model=model, instructions=instructions, cache=True)

        return JudgePort(setup=setup, timeout_s=settings.approval_judge_timeout_s)


def _said(messages: Sequence[Message]) -> list[str]:
    return [extract_text(ReferenceBlocks.spelled_out(m.content)) for m in messages]


async def _judge_instructions(runs: RunRepository, thread: Thread) -> list[Instruction]:
    own = _said(await runs.user_inputs(thread.thread_uuid))
    root = thread.root_thread_uuid or thread.parent_thread_uuid
    if root is None:
        return [Instruction("user", text) for text in own if text]
    users = _said(await runs.user_inputs(root))
    return [
        *(Instruction("user", text) for text in users if text),
        *(Instruction("delegator", text) for text in own if text),
    ]
