"""SweepJob：清过期的日期块、没人要的临时块和同步 Pod。每个执行器副本都跑，删两遍结果一样。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from atlas_jobs import Job, JobContext, NoParams

from ..release import Retention
from ..runs import RunQueue
from .kube import SyncPods

__all__ = ["SweepJob"]


class SweepJob(Job):
    type = "dataplatform.sweep"
    description = "清掉过了保留期的数据、没人要的临时块和同步 Pod"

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
        # ★ 先列 Pod、再查谁在用：名字总是先记进运行表、再去起
        names = await self._pods.names()
        _, used = await self._queue.in_use()
        # 逐个：没人要的 Pod，平时没有
        for name in names:
            if name not in used:
                await self._pods.remove(name)
        await self._retention.execute(self._today())
