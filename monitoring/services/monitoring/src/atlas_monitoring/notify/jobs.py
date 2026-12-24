"""NotifyJob：定时存下该发的通知，再发出去。"""

from __future__ import annotations

from atlas_jobs import Job, JobContext, NoParams

from .service import NotifyService

__all__ = ["NotifyJob"]


class NotifyJob(Job):
    type = "monitoring.notify"
    description = "按路由存下该发的通知，再发出去；没成的过一会儿再试"

    def __init__(self, notify: NotifyService) -> None:
        self._notify = notify

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._notify.plan()
        await self._notify.deliver()
