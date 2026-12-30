from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams

from ..i18n import t
from .service import OutletService

__all__ = ["OutletSync"]

PAGE = 200
SWEEP_AFTER = timedelta(days=1)


class OutletSync(Job):
    type = "dataplatform.outlets"
    description = t("job.outlet")

    def __init__(self, outlets: OutletService, clock: Callable[[], datetime] = utcnow) -> None:
        self._outlets = outlets
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._outlets.publish_alerts()
        await self._outlets.reconcile(PAGE)
        gone = await self._outlets.closed.to_sweep(self._clock() - SWEEP_AFTER, PAGE)
        # 逐个：刚关闭的企业，平时没有
        for tenant_uuid in gone:
            await self._outlets.sweep(tenant_uuid)
