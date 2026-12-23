"""OutletSync：定时对一遍每个企业的发布库。每个副本都跑，同一个企业靠锁一个一个来。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_jobs import Job, JobContext, NoParams

from ..db.types import utcnow
from .service import OutletService

__all__ = ["OutletSync"]

#: 一轮最多处理几个企业
PAGE = 200
#: 清干净之后隔多久再清一遍：比一次任务跑得久就行
SWEEP_AFTER = timedelta(days=1)


class OutletSync(Job):
    type = "dataplatform.outlets"
    description = "开通到一半的企业接着做、给每个企业补新视图、关闭的企业隔天再清一遍"

    def __init__(self, outlets: OutletService, clock: Callable[[], datetime] = utcnow) -> None:
        self._outlets = outlets
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._outlets.reconcile(PAGE)
        gone = await self._outlets.closed.to_sweep(self._clock() - SWEEP_AFTER, PAGE)
        # 逐个：刚关闭的企业，平时没有
        for tenant_uuid in gone:
            await self._outlets.sweep(tenant_uuid)
