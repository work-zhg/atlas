from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete

from ..db.models import FIRE_OPEN, TaskFire, ToldBefore
from ..i18n import t
from ..settings import Settings
from .due import DueTasks
from .following import FireFollower
from .starting import FireStarter

__all__ = ["ScheduleCleanupJob", "SchedulesJob"]

logger = logging.getLogger(__name__)

_FORGET = timedelta(days=30)
_AT_ONCE = 20


class SchedulesJob(Job):
    type = "agent.schedules"
    description = t("job.schedules")

    def __init__(self, due: DueTasks, starter: FireStarter, follower: FireFollower) -> None:
        self._due = due
        self._starter = starter
        self._follower = follower

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._due.claim()
        while claimed := await self._starter.claim():
            # 逐个：各是不同企业、不同的人，各开各的事务；一批最多 20 个
            await asyncio.gather(*(self._start(fire, tenant) for fire, tenant in claimed))
        changed = await self._follower.changed()
        for at in range(0, len(changed), _AT_ONCE):
            # 逐个：各是不同企业、不同的任务，状态和通知要在各自的一个事务里改
            await asyncio.gather(
                *(self._follow(fire, tenant) for fire, tenant in changed[at : at + _AT_ONCE])
            )

    async def _start(self, fire: UUID, tenant: UUID) -> None:
        with TenantScope.enter(tenant):
            try:
                await self._starter.start(fire)
            except Exception:
                logger.exception("定时任务这一次 %s 没能开始，稍后再试", fire)
                await self._starter.failed(fire)

    async def _follow(self, fire: UUID, tenant: UUID) -> None:
        with TenantScope.enter(tenant):
            try:
                await self._follower.follow(fire)
            except Exception:
                logger.exception("定时任务这一次 %s 没跟进上", fire)


class ScheduleCleanupJob(Job):
    type = "agent.schedule_cleanup"
    description = t("job.scheduleCleanup")

    def __init__(self, sessions: Sessions, settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        now = utcnow()
        old = now - timedelta(days=self._settings.schedule_keep_days)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await session.execute(
                    delete(TaskFire).where(
                        TaskFire.created_at < old, TaskFire.status.not_in(FIRE_OPEN)
                    )
                )
                await session.execute(
                    delete(ToldBefore).where(ToldBefore.last_seen_at < now - _FORGET)
                )
                await session.commit()
