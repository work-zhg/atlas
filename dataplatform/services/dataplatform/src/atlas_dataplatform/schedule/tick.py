from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams

from ..i18n import t
from ..release import FreshnessBoard
from .deadline import DeadlineWatch
from .service import ScheduleService

__all__ = ["LiveCleanup", "RecountJob", "ScheduleTick"]


class ScheduleTick(Job):
    type = "dataplatform.schedule"
    description = t("job.schedule")

    def __init__(
        self,
        schedule: ScheduleService,
        deadlines: DeadlineWatch,
        freshness: FreshnessBoard,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._schedule = schedule
        self._deadlines = deadlines
        self._freshness = freshness
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        now = self._clock()
        await self._schedule.advance()
        daily = await self._schedule.open_daily(now)
        live = await self._schedule.open_live(now)
        if daily or live:
            await self._schedule.advance()
        await self._deadlines.overdue(now)
        await self._deadlines.behind(now)
        # 逐个：主题只有几个；没变化时每个只查一次元数据库
        for tables in await self._schedule.freshness_groups():
            await self._freshness.refresh(tables)


class RecountJob(Job):
    type = "dataplatform.recount"
    description = t("job.recount")

    def __init__(self, schedule: ScheduleService) -> None:
        self._schedule = schedule

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._schedule.recount()


class LiveCleanup(Job):
    type = "dataplatform.live-cleanup"
    description = t("job.liveCleanup")

    def __init__(self, schedule: ScheduleService, clock: Callable[[], datetime] = utcnow) -> None:
        self._schedule = schedule
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._schedule.clean_live(self._clock())
