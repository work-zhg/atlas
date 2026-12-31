from __future__ import annotations

from datetime import datetime

from atlas_base import utcnow
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import FIRE_OPEN, FireStatus, FireTrigger, ScheduledTask, TaskFire
from ..errors import Conflict
from ..i18n import t
from .timing import TaskTime

__all__ = ["DueTasks", "TaskStillRunning", "time_of"]

_BATCH = 50
_COUNTED = 1000


class TaskStillRunning(Conflict):
    code = "TASK_STILL_RUNNING"


def time_of(task: ScheduledTask) -> TaskTime:
    return TaskTime.model_validate({"rule": task.time_rule, "timezone": task.timezone})


def _missed(time: TaskTime, due: datetime, now: datetime) -> tuple[int, datetime | None]:
    missed, following = 0, time.next_after(due)
    while following is not None and following <= now and missed < _COUNTED:
        missed += 1
        following = time.next_after(following)
    if following is not None and following <= now:
        following = time.next_after(now)
    return missed, following


class DueTasks:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def claim(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            while await self._claim_some(utcnow()) == _BATCH:
                pass

    async def _claim_some(self, now: datetime) -> int:
        async with self._sessions() as session:
            tasks = (
                await session.scalars(
                    select(ScheduledTask)
                    .where(ScheduledTask.next_at <= now)
                    .order_by(ScheduledTask.next_at, ScheduledTask.id)
                    .limit(_BATCH)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            if not tasks:
                return 0
            unfinished: dict[object, FireStatus] = {
                task: status
                for task, status in await session.execute(
                    select(TaskFire.task_uuid, TaskFire.status).where(
                        TaskFire.task_uuid.in_([t.task_uuid for t in tasks]),
                        TaskFire.status.in_(FIRE_OPEN),
                    )
                )
            }
            for task in tasks:
                session.add(self._fire(task, unfinished.get(task.task_uuid), now))
            await session.commit()
        return len(tasks)

    @staticmethod
    def _fire(task: ScheduledTask, unfinished: FireStatus | None, now: datetime) -> TaskFire:
        due = task.next_at
        assert due is not None
        missed, following = _missed(time_of(task), due, now)
        fire = TaskFire(
            tenant_uuid=task.tenant_uuid,
            task_uuid=task.task_uuid,
            user_uuid=task.user_uuid,
            trigger="due",
            due_at=due,
            merged=missed,
            status="pending",
            next_at=now,
        )
        if unfinished is not None:
            fire.settle("skipped", "waiting" if unfinished == "waiting" else "busy", now)
        task.advance(following)
        return fire

    @staticmethod
    async def fire_now(
        session: AsyncSession, task: ScheduledTask, trigger: FireTrigger = "manual"
    ) -> TaskFire:
        await session.refresh(task, with_for_update=True)
        unfinished = await session.scalar(
            select(TaskFire.status).where(
                TaskFire.task_uuid == task.task_uuid, TaskFire.status.in_(FIRE_OPEN)
            )
        )
        if unfinished is not None:
            waiting = unfinished == "waiting"
            raise TaskStillRunning(
                t("schedule.stillWaiting") if waiting else t("schedule.stillRunning")
            )
        now = utcnow()
        fire = TaskFire(
            task_uuid=task.task_uuid,
            user_uuid=task.user_uuid,
            trigger=trigger,
            due_at=now,
            status="pending",
            next_at=now,
        )
        session.add(fire)
        await session.flush()
        return fire
