from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.owner import OwnerIdentity
from ..auth.principal import Principal
from ..auth.uc import UCClient
from ..db.models import FireReason, ScheduledTask
from ..device.gateway import DeviceGateway
from ..device.sessions import InvalidPlacement
from ..errors import AgentIsArchived, AppError, Forbidden, NotFound
from ..settings import Settings
from .form import CheckedPlan, PlanCheck

__all__ = ["StartCheck", "StartVerdict"]


@dataclass(frozen=True)
class StartVerdict:
    answer: Literal["go", "skip", "not_started", "stop"]
    reason: FireReason | None = None
    principal: Principal | None = None
    plan: CheckedPlan | None = None


class StartCheck:
    def __init__(self, session: AsyncSession, settings: Settings, uc: UCClient | None) -> None:
        self._session = session
        self._settings = settings
        self._uc = uc
        self._devices = DeviceGateway(settings)

    async def check(self, task: ScheduledTask) -> StartVerdict:
        owner = OwnerIdentity(self._session, self._settings, self._uc)
        try:
            principal = await owner.of(task.user_uuid)
        except AppError as exc:
            _raise_outage(exc)
            return StartVerdict("skip", "no_access")
        try:
            plan = await PlanCheck(self._session, principal, self._uc).check(
                agent=task.agent_uuid,
                device=task.device_uuid,
                model=task.model,
                approval_mode=task.approval_mode,
            )
        except (NotFound, Forbidden, AgentIsArchived):
            return StartVerdict("stop", "agent_gone")
        except InvalidPlacement:
            return StartVerdict("stop", "device_gone")
        except AppError as exc:
            _raise_outage(exc)
            return StartVerdict("not_started", "bad_settings")
        if plan.device is not None and not await self._devices.online(plan.device):
            return StartVerdict("not_started", "device_offline")
        return StartVerdict("go", principal=principal, plan=plan)


def _raise_outage(exc: AppError) -> None:
    if exc.status_code >= 500:
        raise exc
