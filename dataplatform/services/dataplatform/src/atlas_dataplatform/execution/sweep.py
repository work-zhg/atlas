from __future__ import annotations

from collections.abc import Callable
from datetime import date

from atlas_jobs import Job, JobContext, NoParams

from ..i18n import t
from ..release import Retention
from ..runs import RunQueue
from .kube import SyncPods

__all__ = ["SweepJob"]


class SweepJob(Job):
    type = "dataplatform.sweep"
    description = t("job.sweep")

    def __init__(
        self,
        retention: Retention,
        pods: SyncPods,
        queue: RunQueue,
        today: Callable[[], date],
    ) -> None:
        self._retention = retention
        self._pods = pods
        self._queue = queue
        self._today = today

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        names = await self._pods.names()
        _, used = await self._queue.in_use()
        # 逐个：没人要的 Pod，平时没有
        for name in names:
            if name not in used:
                await self._pods.remove(name)
        await self._retention.execute(self._today())
