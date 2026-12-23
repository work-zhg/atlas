"""定时叫醒调度。每个副本都跑，每一步都能重复做。

ScheduleTick   每几秒：开批次 → 放行、结算、补数据往前走 → 到点了没有 → 数据更新情况
RecountJob     每几分钟：隔天再对一次账（要去业务库数行，慢，不和上面的挤在一起）
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from atlas_jobs import Job, JobContext, NoParams

from ..db.types import utcnow
from ..release import FreshnessBoard
from .deadline import DeadlineWatch
from .service import ScheduleService

__all__ = ["RecountJob", "ScheduleTick"]


class ScheduleTick(Job):
    type = "dataplatform.schedule"
    description = "开每日批次、放行上游齐了的任务、补数据往前走、盯最晚完成时间"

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
        # 先放行：开批次要去业务库读清单，业务库慢的时候别耽误已经开了的批次
        await self._schedule.advance()
        if await self._schedule.open_daily(now):
            await self._schedule.advance()
        await self._deadlines.overdue(now)
        tables = await self._schedule.topic_tables()
        # 逐个：主题只有几个；没变化时每个只查一次元数据库
        for topic in tables.values():
            await self._freshness.refresh(topic)


class RecountJob(Job):
    type = "dataplatform.recount"
    description = "隔天再数一遍前一天的行数，后来又多了就连下游重跑"

    def __init__(self, schedule: ScheduleService) -> None:
        self._schedule = schedule

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._schedule.recount()
