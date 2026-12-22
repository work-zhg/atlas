"""管理接口：宿主挂到自己的 FastAPI 应用上（JobRoutes(jobs, guard).router）。

    GET   /jobs        每个实例上的实例任务：周期、正在不在跑、下一轮、运行与失败次数、最近一轮

★ 这一版只读：实例任务定义在代码里，没有可改的东西；新建、暂停、立即触发、执行历史等集群任务
  实现后再加。
★ 实例任务每个进程各跑一份、指标在各自的内存里：回应请求的那个实例现读，其余实例取它们最近一次
  报到状态板上的（board.py，最多晚 12 秒左右）；没接状态板时只有回应请求的那一个。进程重启后
  计数清零。
★ 每个请求先经 JobGuard 鉴权。库不认识用户中心和操作码。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Protocol

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .board import InstanceReport
from .instance import InstanceMetrics
from .scheduler import JobScheduler

__all__ = ["JobGuard", "JobRoutes"]


class JobGuard(Protocol):
    """谁能看定时任务：返回操作人，没权限就抛 HTTPException(403)。"""

    async def view(self, request: Request) -> str: ...


class InstanceJobOut(BaseModel):
    type: str
    description: str
    scope: Literal["instance"] = Field(description="instance = 每个实例各跑一份")
    every: float = Field(description="两轮之间隔多久（秒）")
    jitter: float = Field(description="每轮在 every 上随机加减的秒数")
    running: bool
    next_fire_at: datetime | None = Field(description="下一轮大约什么时候开始；正在跑时为空")
    runs: int
    failures: int
    consecutive_failures: int = Field(description="连续失败次数，成功一次就清零")
    last_started_at: datetime | None
    last_finished_at: datetime | None
    last_duration_s: float | None
    last_error: str | None


class InstanceOut(BaseModel):
    instance: str
    reported_at: datetime = Field(description="下面的数是什么时候的")
    jobs: list[InstanceJobOut]


class JobsOut(BaseModel):
    instance: str = Field(description="回应这个请求的实例")
    jobs: list[InstanceJobOut] = Field(description="回应这个请求的实例上的情况")
    instances: list[InstanceOut] = Field(description="全部实例，含回应这个请求的")


def _out(m: InstanceMetrics) -> InstanceJobOut:
    return InstanceJobOut(
        type=m.type,
        description=m.description,
        scope="instance",
        every=m.every,
        jitter=m.jitter,
        running=m.running,
        next_fire_at=m.next_fire_at,
        runs=m.runs,
        failures=m.failures,
        consecutive_failures=m.consecutive_failures,
        last_started_at=m.last_started_at,
        last_finished_at=m.last_finished_at,
        last_duration_s=m.last_duration_s,
        last_error=m.last_error,
    )


def _instance_out(report: InstanceReport) -> InstanceOut:
    return InstanceOut(
        instance=report.instance,
        reported_at=report.reported_at,
        jobs=sorted((_out(m) for m in report.jobs), key=lambda j: j.type),
    )


class JobRoutes:
    def __init__(self, jobs: JobScheduler, guard: JobGuard, *, prefix: str = "/jobs") -> None:
        self._jobs = jobs
        self._guard = guard
        self.router = APIRouter(prefix=prefix, tags=["jobs"])
        self.router.add_api_route("", self.list, methods=["GET"], response_model=JobsOut)

    async def list(self, request: Request) -> JobsOut:
        await self._guard.view(request)
        instances = [_instance_out(r) for r in await self._jobs.reports()]
        mine = next(i for i in instances if i.instance == self._jobs.instance)
        return JobsOut(instance=mine.instance, jobs=mine.jobs, instances=instances)
