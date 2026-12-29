from __future__ import annotations

from atlas_jobs import Job, JobContext, NoParams

from ..i18n import t
from .service import NotifyService

__all__ = ["NotifyJob"]


class NotifyJob(Job):
    type = "monitoring.notify"
    description = t("job.notify")

    def __init__(self, notify: NotifyService) -> None:
        self._notify = notify

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._notify.plan()
        await self._notify.deliver()
