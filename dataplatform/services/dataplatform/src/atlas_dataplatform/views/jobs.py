from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams

from ..i18n import t
from .retired import RetiredOutlets
from .service import ViewService

__all__ = ["PublishViews", "RegisterViews", "SweepClosed"]

REGISTER_PAGE = 500
SWEEP_PAGE = 200
SWEEP_AFTER = timedelta(days=1)


class PublishViews(Job):
    type = "dataplatform.publish-views"
    description = t("job.publishViews")

    def __init__(self, views: ViewService) -> None:
        self._views = views

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._views.publish()


class RegisterViews(Job):
    type = "dataplatform.register-views"
    description = t("job.registerViews")

    def __init__(self, views: ViewService) -> None:
        self._views = views

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._views.register_missing(REGISTER_PAGE)


class SweepClosed(Job):
    type = "dataplatform.sweep-closed"
    description = t("job.sweepClosed")

    def __init__(
        self,
        views: ViewService,
        retired: RetiredOutlets,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._views = views
        self._retired = retired
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._retired.drop_all(SWEEP_PAGE)
        gone = await self._views.closed.to_sweep(self._clock() - SWEEP_AFTER, SWEEP_PAGE)
        # 逐个：刚关闭的企业，平时没有
        for tenant_uuid in gone:
            await self._views.sweep(tenant_uuid)
