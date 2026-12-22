"""状态板（c4-model/infra-platform/code-jobs.html 的 JobBoard）：把每个实例的运行情况放到一处，
管理接口因此能一次列出全部实例，而不只是回应请求的那一个。

    每个实例 ── 每 10 秒 report ──▶  状态板（宿主给：atlas_opsapi 建在宿主的库里）
    管理接口 ── reports ──────────▶  60 秒内报过的全部实例

★ 本库不带存储：没接状态板时只看得到本实例。
★ 正常停机的实例自己撤掉；崩掉的不再上报，60 秒后不再显示。
★ 上报失败只记日志，不影响任务本身。
"""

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
    """一个实例的全部任务，截止到 reported_at。"""

    instance: str
    reported_at: datetime
    jobs: list[InstanceMetrics]


class JobBoard(Protocol):
    async def report(self, instance: str, jobs: list[InstanceMetrics]) -> None:
        """记下这个实例现在的情况，盖掉它上一次报的。"""

    async def withdraw(self, instance: str) -> None:
        """这个实例正常停机了。"""

    async def reports(self) -> list[InstanceReport]:
        """STALE_AFTER_S 之内报过的全部实例。"""


class MetricsSource(Protocol):
    instance: str

    def metrics(self) -> list[InstanceMetrics]: ...


class ReportStatus(Job):
    """上报本身也是一个定时任务，但不列在管理接口里：它不是宿主的任务。"""

    type: ClassVar[str] = "atlas_jobs.report"

    def __init__(self, source: MetricsSource, board: JobBoard) -> None:
        self._source = source
        self._board = board

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._board.report(self._source.instance, self._source.metrics())
