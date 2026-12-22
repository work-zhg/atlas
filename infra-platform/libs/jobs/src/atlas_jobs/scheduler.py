"""库的入口（c4-model/infra-platform/code-jobs.html 的 JobScheduler）。"""

from __future__ import annotations

import logging
import os
import socket
from datetime import UTC, datetime
from typing import Literal

from .board import REPORT_EVERY_S, InstanceReport, JobBoard, ReportStatus
from .instance import InstanceMetrics, InstanceRunner
from .job import Job
from .registry import InstanceJob, JobRegistry

logger = logging.getLogger(__name__)


class JobScheduler:
    """注册任务、起停调度。

    ★ 停机由宿主调 stop()，时机由宿主决定：比如 Run 执行器要先交接完，交接期间续租这个
      实例任务还得一直跑，所以宿主在自己的收尾做完之后再调。不该在停机时继续的任务
      （比如兜底），在 execute 开头自己判断「停机中」就返回。
    """

    def __init__(self, *, instance: str | None = None) -> None:
        """instance：这个进程的标识，管理接口里显示；默认「主机名:进程号」（K8s 里主机名就是
        Pod 名）。宿主别处已经有实例标识的，传进来保持一致。"""
        self.instance = instance or f"{socket.gethostname()}:{os.getpid()}"
        self._registry = JobRegistry()
        self._runner: InstanceRunner | None = None
        self._board: JobBoard | None = None
        self._reporter: InstanceRunner | None = None

    def register(
        self,
        job: Job,
        *,
        scope: Literal["instance"],
        every: float,
        jitter: float = 0.0,
    ) -> None:
        if self._runner is not None:
            raise RuntimeError("调度已经启动，不能再注册任务")
        self._registry.register(job, scope=scope, every=every, jitter=jitter)

    def share(self, board: JobBoard) -> None:
        """接上状态板：起来之后定期上报本实例的情况，reports() 能看到全部实例。start 之前调。"""
        if self._runner is not None:
            raise RuntimeError("调度已经启动，不能再接状态板")
        self._board = board

    def start(self) -> None:
        """起本进程的全部实例任务。要在宿主的事件循环里调用。"""
        if self._runner is None:
            jobs = self._registry.instance_jobs()
            self._runner = InstanceRunner(jobs)
            if self._board is not None and jobs:
                report = ReportStatus(self, self._board)
                self._reporter = InstanceRunner([InstanceJob(report, REPORT_EVERY_S, jitter=2.0)])
        self._runner.start()
        if self._reporter is not None:
            self._reporter.start()

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.stop()
        if self._reporter is not None and self._board is not None:
            await self._reporter.stop()
            try:
                await self._board.withdraw(self.instance)
            except Exception:
                # 撤不掉只是在管理页上多留一分钟，不拦着停机
                logger.warning("停机时没能从状态板撤掉 %s", self.instance, exc_info=True)

    def metrics(self) -> list[InstanceMetrics]:
        """每个实例任务最近一次的开始、结束、耗时、连续失败次数。还没启动时是空的。"""
        return self._runner.metrics() if self._runner is not None else []

    async def reports(self) -> list[InstanceReport]:
        """全部实例的情况，按实例标识排。本实例现读内存，其余取它们最近一次上报的。"""
        mine = InstanceReport(self.instance, datetime.now(UTC), self.metrics())
        others = await self._board.reports() if self._board is not None else []
        return sorted(
            [mine, *(r for r in others if r.instance != self.instance)], key=lambda r: r.instance
        )
