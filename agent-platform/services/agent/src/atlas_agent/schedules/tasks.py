from __future__ import annotations

import re
from contextlib import suppress
from datetime import datetime
from uuid import UUID

from atlas_base import localize, said, utcnow, uuid7
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.principal import Principal
from ..auth.uc import UCClient
from ..db.models import ScheduledTask, TaskFire
from ..errors import Conflict, NotFound
from ..i18n import t
from ..notifications import Inbox, InboxPage, Outbox
from ..schemas.scheduled_task import (
    FireFilter,
    ScheduledTaskCreate,
    ScheduledTaskIn,
    TaskFilter,
    TaskTimeIn,
    TaskTimesOut,
)
from ..services.run import RunService
from ..settings import Settings
from .due import DueTasks, time_of
from .form import CheckedPlan, PlanCheck
from .repository import FireRow, ScheduledTaskRepository, TaskRow
from .rules import TaskLimits
from .timing import InvalidTaskTime, TaskTime

__all__ = ["ScheduledTasks", "TaskFolder", "TooManyTasks"]

_NAME_MAX = 128


class TooManyTasks(Conflict):
    code = "TOO_MANY_TASKS"


class TaskFolder:
    _BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]+')
    _MAX = 80
    _TRIES = 50

    def __init__(self, repository: ScheduledTaskRepository) -> None:
        self._repository = repository

    @classmethod
    def clean(cls, name: str) -> str:
        plain = cls._BAD.sub(" ", name)[: cls._MAX].strip(" .")
        return re.sub(r"\s+", " ", plain) or localize(t("schedule.unnamed"))

    async def for_new(self, owner: UUID, name: str) -> str:
        base = f"{localize(t('schedule.folder'))}/{self.clean(name)}"
        tries = [base, *(f"{base} {n}" for n in range(2, self._TRIES))]
        taken = await self._repository.folders_taken(owner, tries)
        return next((f for f in tries if f not in taken), f"{base} {uuid7().hex[-8:]}")


class ScheduledTasks:
    def __init__(
        self, session: AsyncSession, settings: Settings, principal: Principal, uc: UCClient | None
    ) -> None:
        self._session = session
        self._me = principal
        self._limits = TaskLimits.of(settings)
        self._plans = PlanCheck(session, principal, uc)
        self._repository = ScheduledTaskRepository(session)

    async def page(
        self, *, state: TaskFilter | None, q: str, page: int, size: int
    ) -> tuple[list[TaskRow], int]:
        return await self._repository.page_of(self._me.uid, state=state, q=q, page=page, size=size)

    async def get(self, task_uuid: UUID) -> TaskRow:
        return await self._repository.row(await self._mine(task_uuid))

    async def create(self, form: ScheduledTaskCreate) -> TaskRow:
        if form.id is not None:
            already = await self._repository.get(form.id, owner=self._me.uid)
            if already is not None:
                return await self._repository.row(already)
        time, plan = self._time(form), await self._plan(form)
        task = ScheduledTask(
            task_uuid=form.id or uuid7(),
            user_uuid=self._me.uid,
            workspace_dir=await TaskFolder(self._repository).for_new(self._me.uid, form.name),
            enabled=False,
            paused_because="owner",
        )
        self._fill(task, form, time, plan)
        if form.enabled:
            await self._turn_on(task, time)
        try:
            async with self._session.begin_nested():
                self._session.add(task)
        except IntegrityError as exc:
            raise Conflict(t("schedule.justCreated")) from exc
        return await self._saved(task)

    async def update(self, task_uuid: UUID, form: ScheduledTaskIn) -> TaskRow:
        task = await self._mine(task_uuid, lock=True)
        before = time_of(task)
        time, plan = self._time(form, task.timezone), await self._plan(form)
        self._fill(task, form, time, plan)
        if task.enabled and time != before:
            task.enable(self._next(time))
        return await self._saved(task)

    async def enable(self, task_uuid: UUID) -> TaskRow:
        task = await self._mine(task_uuid, lock=True)
        if not task.enabled:
            time = time_of(task)
            time.check(self._limits.min_interval)
            await self._plans.check(
                agent=task.agent_uuid,
                device=task.device_uuid,
                model=task.model,
                approval_mode=task.approval_mode,
            )
            await self._turn_on(task, time)
        return await self._saved(task)

    async def pause(self, task_uuid: UUID) -> TaskRow:
        task = await self._mine(task_uuid, lock=True)
        if task.enabled:
            task.pause("owner")
        return await self._saved(task)

    async def copy(self, task_uuid: UUID) -> TaskRow:
        source = await self._mine(task_uuid)
        name = localize(t("schedule.copyName", name=source.name))[:_NAME_MAX]
        copied = ScheduledTask(
            task_uuid=uuid7(),
            user_uuid=self._me.uid,
            name=name,
            agent_uuid=source.agent_uuid,
            device_uuid=source.device_uuid,
            workspace_dir=await TaskFolder(self._repository).for_new(self._me.uid, name),
            instructions=source.instructions,
            model=source.model,
            approval_mode=source.approval_mode,
            time_rule=source.time_rule,
            timezone=source.timezone,
            notice=source.notice,
            enabled=False,
            paused_because="owner",
        )
        self._session.add(copied)
        return await self._saved(copied)

    async def delete(self, task_uuid: UUID, runs: RunService) -> None:
        task = await self._mine(task_uuid)
        unfinished = await self._repository.open_fire(task_uuid)
        if unfinished is not None and unfinished.run_uuid is not None:
            with suppress(Conflict, NotFound):
                await runs.cancel(unfinished.run_uuid)
        await Outbox(self._session).settle_from(self._fires_of(task_uuid), utcnow())
        await self._repository.delete(task)

    async def run_now(self, task_uuid: UUID) -> FireRow:
        task = await self._mine(task_uuid)
        return FireRow(await DueTasks.fire_now(self._session, task), None, "")

    async def fires(
        self, task_uuid: UUID, *, show: FireFilter | None, page: int, size: int
    ) -> tuple[list[FireRow], int]:
        await self._mine(task_uuid)
        return await self._repository.fires_of(task_uuid, show=show, page=page, size=size)

    async def notifications(self, task_uuid: UUID, *, page: int, size: int) -> InboxPage:
        await self._mine(task_uuid)
        inbox = Inbox(self._session, self._me.uid)
        return await inbox.page(sources=self._fires_of(task_uuid), page=page, size=size)

    def upcoming(self, form: TaskTimeIn) -> TaskTimesOut:
        zone = form.timezone or self._me.timezone
        time = TaskTime(rule=form.time, timezone=zone)
        try:
            time.check(self._limits.min_interval)
        except InvalidTaskTime as exc:
            return TaskTimesOut(next=[], timezone=zone, wrong=said(exc))
        return TaskTimesOut(next=time.upcoming(utcnow()), timezone=zone)

    async def _mine(self, task_uuid: UUID, *, lock: bool = False) -> ScheduledTask:
        task = await self._repository.get(task_uuid, owner=self._me.uid, lock=lock)
        if task is None:
            raise NotFound(t("schedule.missing"), task_id=str(task_uuid))
        return task

    def _time(self, form: ScheduledTaskIn, current: str | None = None) -> TaskTime:
        zone = form.timezone or current or self._me.timezone
        time = TaskTime(rule=form.time, timezone=zone)
        time.check(self._limits.min_interval)
        return time

    async def _plan(self, form: ScheduledTaskIn) -> CheckedPlan:
        return await self._plans.check(
            agent=form.agent_id,
            device=form.device_id,
            model=form.model,
            approval_mode=form.approval_mode,
        )

    @staticmethod
    def _fill(
        task: ScheduledTask, form: ScheduledTaskIn, time: TaskTime, plan: CheckedPlan
    ) -> None:
        task.name, task.instructions = form.name, form.instructions
        task.agent_uuid, task.device_uuid = plan.agent, plan.device
        task.model, task.approval_mode = plan.model, plan.approval_mode
        task.time_rule, task.timezone = time.rule.model_dump(mode="json"), time.timezone
        task.notice = form.notice.model_dump(mode="json")

    async def _turn_on(self, task: ScheduledTask, time: TaskTime) -> None:
        most = self._limits.max_enabled
        if await self._repository.enabled_count(self._me.uid, but=task.task_uuid) >= most:
            raise TooManyTasks(t("schedule.tooMany", count=most))
        task.enable(self._next(time))

    @staticmethod
    def _next(time: TaskTime) -> datetime:
        following = time.next_after(utcnow())
        if following is None:
            raise InvalidTaskTime(t("schedule.neverRuns"))
        return following

    @staticmethod
    def _fires_of(task_uuid: UUID) -> Select[tuple[UUID]]:
        return select(TaskFire.fire_uuid).where(TaskFire.task_uuid == task_uuid)

    async def _saved(self, task: ScheduledTask) -> TaskRow:
        await self._session.flush()
        await self._session.refresh(task)
        return await self._repository.row(task)
