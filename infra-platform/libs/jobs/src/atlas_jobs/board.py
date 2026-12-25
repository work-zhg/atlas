from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Protocol

from .instance import InstanceMetrics
from .job import Job, JobContext, NoParams

__all__ = ["REPORT_EVERY_S", "STALE_AFTER_S", "InstanceReport", "JobBoard", "ReportStatus"]

REPORT_EVERY_S = 10.0
STALE_AFTER_S = 60.0


@dataclass(frozen=True)
class InstanceReport:
    instance: str
    reported_at: datetime
    jobs: list[InstanceMetrics]


class JobBoard(Protocol):
    async def report(self, instance: str, jobs: list[InstanceMetrics]) -> None: ...

    async def withdraw(self, instance: str) -> None: ...

    async def reports(self) -> list[InstanceReport]: ...


class MetricsSource(Protocol):
    instance: str

    def metrics(self) -> list[InstanceMetrics]: ...


class ReportStatus(Job):
    type: ClassVar[str] = "atlas_jobs.report"

    def __init__(self, source: MetricsSource, board: JobBoard) -> None:
        self._source = source
        self._board = board

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._board.report(self._source.instance, self._source.metrics())
