from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .job import Job


@dataclass(frozen=True)
class InstanceJob:
    job: Job
    every: float
    jitter: float


class JobRegistry:
    def __init__(self) -> None:
        self._instance: dict[str, InstanceJob] = {}

    def register(
        self,
        job: Job,
        *,
        scope: Literal["instance"],
        every: float,
        jitter: float = 0.0,
    ) -> None:
        if scope != "instance":
            raise ValueError(f"不支持的作用域：{scope!r}（这一版只有实例任务）")
        name = getattr(type(job), "type", "")
        if not name:
            raise ValueError(f"{type(job).__name__} 没有声明 type")
        if name in self._instance:
            raise ValueError(f"任务类型重复注册：{name}")
        if every <= 0:
            raise ValueError(f"{name} 的间隔必须大于 0：{every}")
        if not 0 <= jitter < every:
            raise ValueError(f"{name} 的抖动必须在 [0, 间隔) 之内：{jitter}")
        self._instance[name] = InstanceJob(job=job, every=every, jitter=jitter)

    def instance_jobs(self) -> list[InstanceJob]:
        return list(self._instance.values())
