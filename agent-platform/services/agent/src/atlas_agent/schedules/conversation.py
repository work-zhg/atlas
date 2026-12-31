from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_base import speaking
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.principal import Principal
from ..auth.uc import UCClient
from ..domain.run_executor import RunExecutor
from ..redisx import get_redis_component
from ..schemas.run import RunCreate
from ..schemas.thread import ThreadCreate
from ..services.run import RunService
from ..services.thread import TaskOrigin, ThreadService
from ..settings import Settings
from .form import CheckedPlan

if TYPE_CHECKING:
    from ..memory import MemoryRuntime

__all__ = ["Errand", "TaskConversations"]


@dataclass(frozen=True)
class Errand:
    plan: CheckedPlan
    title: str
    workspace_dir: str
    instructions: str
    origin: TaskOrigin


@dataclass(frozen=True)
class TaskConversations:
    settings: Settings
    uc: UCClient | None
    executor: RunExecutor
    memory: MemoryRuntime | None

    async def open(self, session: AsyncSession, principal: Principal, errand: Errand) -> UUID:
        threads = ThreadService(session, self.settings, uc=self.uc, memory=self.memory)
        plan = errand.plan
        with speaking(principal.locale):
            thread = await threads.create(
                ThreadCreate(
                    agent_id=plan.agent,
                    title=errand.title,
                    workspace_dir=errand.workspace_dir if plan.device is None else None,
                    device_id=plan.device,
                    project_dir=plan.project_dir(errand.workspace_dir),
                ),
                principal=principal,
                origin=errand.origin,
            )
        return thread.id

    async def send(
        self, session: AsyncSession, principal: Principal, thread: UUID, errand: Errand
    ) -> UUID:
        with speaking(principal.locale):
            accepted = await self.runs(session).create(
                thread,
                RunCreate(
                    content=[{"type": "text", "text": errand.instructions}],
                    model=errand.plan.model,
                    approval_mode=errand.plan.approval_mode,
                ),
                idempotency_key=None,
                initiator=principal.uid,
                auth_uid=principal.auth_uid,
                timezone=principal.timezone,
            )
        return accepted.run_id

    def runs(self, session: AsyncSession) -> RunService:
        return RunService(session, get_redis_component().events, self.settings, self.executor)
