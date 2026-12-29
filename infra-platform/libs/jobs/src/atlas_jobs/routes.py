from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal, Protocol

from atlas_base import localize
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .board import InstanceReport
from .instance import InstanceMetrics
from .scheduler import JobScheduler

__all__ = ["JobGuard", "JobRoutes"]


class JobGuard(Protocol):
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


def _out(m: InstanceMetrics, description: str) -> InstanceJobOut:
    return InstanceJobOut(
        type=m.type,
        description=localize(description or m.description),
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


def _instance_out(report: InstanceReport, describe: Callable[[str], str]) -> InstanceOut:
    return InstanceOut(
        instance=report.instance,
        reported_at=report.reported_at,
        jobs=sorted((_out(m, describe(m.type)) for m in report.jobs), key=lambda j: j.type),
    )


class JobRoutes:
    def __init__(self, jobs: JobScheduler, guard: JobGuard, *, prefix: str = "/jobs") -> None:
        self._jobs = jobs
        self._guard = guard
        self.router = APIRouter(prefix=prefix, tags=["jobs"])
        self.router.add_api_route("", self.list, methods=["GET"], response_model=JobsOut)

    async def list(self, request: Request) -> JobsOut:
        await self._guard.view(request)
        instances = [_instance_out(r, self._jobs.describe) for r in await self._jobs.reports()]
        mine = next(i for i in instances if i.instance == self._jobs.instance)
        return JobsOut(instance=mine.instance, jobs=mine.jobs, instances=instances)
