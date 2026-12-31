from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from atlas_base import localize, utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.principal import Principal
from ..db.models import Device, TaskFire
from ..device.gateway import DeviceGateway
from ..errors import Conflict, NotFound
from ..i18n import t
from ..repositories.device import DeviceRepository
from ..schemas.scheduled_task import TaskTrialIn
from ..services.thread import TaskOrigin
from .conversation import Errand, TaskConversations
from .form import PlanCheck
from .repository import FireRow, ScheduledTaskRepository
from .tasks import TaskFolder

__all__ = ["DeviceIsOffline", "TaskTrials"]

_CHECK_AGAIN = timedelta(minutes=2)
_TITLE_MAX = 200


class DeviceIsOffline(Conflict):
    code = "DEVICE_OFFLINE"

    def __init__(self, device: Device | None) -> None:
        name = device.name if device is not None else t("device.defaultName")
        super().__init__(t("device.offline", name=name))


class TaskTrials:
    def __init__(
        self, session: AsyncSession, conversations: TaskConversations, principal: Principal
    ) -> None:
        self._session = session
        self._conversations = conversations
        self._me = principal
        self._repository = ScheduledTaskRepository(session)

    async def start(self, form: TaskTrialIn) -> FireRow:
        c, now = self._conversations, utcnow()
        plan = await PlanCheck(self._session, self._me, c.uc).check(
            agent=form.agent_id,
            device=form.device_id,
            model=form.model,
            approval_mode=form.approval_mode,
        )
        if plan.device is not None and not await DeviceGateway(c.settings).online(plan.device):
            raise DeviceIsOffline(await DeviceRepository(self._session).get(plan.device))
        errand = Errand(
            plan=plan,
            title=localize(t("schedule.trialTitle", name=form.name))[:_TITLE_MAX],
            workspace_dir=await self._folder(form),
            instructions=form.instructions,
            origin=TaskOrigin(form.task_id, trial=True),
        )
        fire = TaskFire(
            user_uuid=self._me.uid,
            trigger="try",
            due_at=now,
            status="pending",
            next_at=now + _CHECK_AGAIN,
            thread_uuid=await c.open(self._session, self._me, errand),
        )
        self._session.add(fire)
        await self._session.commit()
        assert fire.thread_uuid is not None
        fire.opened(await c.send(self._session, self._me, fire.thread_uuid, errand))
        await self._session.commit()
        return FireRow(fire, None, "")

    async def _folder(self, form: TaskTrialIn) -> str:
        if form.task_id is None:
            return await TaskFolder(self._repository).for_new(self._me.uid, form.name)
        return await self._folder_of(form.task_id)

    async def _folder_of(self, task_uuid: UUID) -> str:
        task = await self._repository.get(task_uuid, owner=self._me.uid)
        if task is None:
            raise NotFound(t("schedule.missing"), task_id=str(task_uuid))
        return task.workspace_dir
