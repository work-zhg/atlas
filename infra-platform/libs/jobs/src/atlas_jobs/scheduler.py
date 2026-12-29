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
    def __init__(self, *, instance: str | None = None) -> None:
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
        if self._runner is not None:
            raise RuntimeError("调度已经启动，不能再接状态板")
        self._board = board

    def start(self) -> None:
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
                logger.warning("停机时没能从状态板撤掉 %s", self.instance, exc_info=True)

    def metrics(self) -> list[InstanceMetrics]:
        return self._runner.metrics() if self._runner is not None else []

    def describe(self, type: str) -> str:
        return next((m.description for m in self.metrics() if m.type == type), "")

    async def reports(self) -> list[InstanceReport]:
        mine = InstanceReport(self.instance, datetime.now(UTC), self.metrics())
        others = await self._board.reports() if self._board is not None else []
        return sorted(
            [mine, *(r for r in others if r.instance != self.instance)], key=lambda r: r.instance
        )
