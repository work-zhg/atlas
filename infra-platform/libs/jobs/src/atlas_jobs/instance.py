from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from atlas_base import background

from .job import Job, JobContext
from .registry import InstanceJob

logger = logging.getLogger(__name__)

FIRST_RUN_S = (60.0, 300.0)


@dataclass
class InstanceMetrics:
    type: str
    every: float
    jitter: float = 0.0
    description: str = ""
    running: bool = False
    next_fire_at: datetime | None = None
    runs: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    last_started_at: datetime | None = None
    last_finished_at: datetime | None = None
    last_duration_s: float | None = None
    last_error: str | None = None
    last_success_at: datetime | None = None


class InstanceRunner:
    def __init__(self, jobs: list[InstanceJob], *, rng: random.Random | None = None) -> None:
        self._jobs = jobs
        self._rng = rng or random.Random()
        self._metrics = {
            j.job.type: InstanceMetrics(
                type=j.job.type, every=j.every, jitter=j.jitter, description=j.job.description
            )
            for j in jobs
        }
        self._loops: list[asyncio.Task[None]] = []
        sync = sum(1 for j in jobs if not inspect.iscoroutinefunction(j.job.execute))
        self._pool = (
            ThreadPoolExecutor(max_workers=sync, thread_name_prefix="atlas-jobs") if sync else None
        )

    def start(self) -> None:
        if self._loops:
            return
        for entry in self._jobs:
            self._loops.append(
                asyncio.create_task(
                    self._loop(entry),
                    name=f"job:{entry.job.type}",
                    context=contextvars.Context(),
                )
            )

    async def stop(self) -> None:
        for task in self._loops:
            task.cancel()
        for task in self._loops:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._loops.clear()
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def metrics(self) -> list[InstanceMetrics]:
        return [replace(m) for m in self._metrics.values()]

    def _delay(self, entry: InstanceJob) -> float:
        return entry.every + self._rng.uniform(-entry.jitter, entry.jitter)

    def _first_delay(self, entry: InstanceJob) -> float:
        return min(self._delay(entry), self._rng.uniform(*FIRST_RUN_S))

    async def _loop(self, entry: InstanceJob) -> None:
        metrics = self._metrics[entry.job.type]
        delay = self._first_delay(entry)
        while True:
            metrics.next_fire_at = datetime.now(UTC) + timedelta(seconds=delay)
            await asyncio.sleep(delay)
            await self._run_once(entry)
            delay = self._delay(entry)

    async def _run_once(self, entry: InstanceJob) -> None:
        job = entry.job
        metrics = self._metrics[job.type]
        fired_at = datetime.now(UTC)
        started = time.monotonic()
        metrics.last_started_at = fired_at
        metrics.running, metrics.next_fire_at = True, None
        ctx = JobContext(job_name=job.type, fired_at=fired_at)
        with background(f"job:{job.type}"):
            try:
                await self._execute(job, ctx, metrics)
            finally:
                metrics.running = False
                metrics.runs += 1
                metrics.last_finished_at = datetime.now(UTC)
                metrics.last_duration_s = time.monotonic() - started

    async def _execute(self, job: Job, ctx: JobContext, metrics: InstanceMetrics) -> None:
        try:
            params = job.Params()
            if inspect.iscoroutinefunction(job.execute):
                await job.execute(ctx, params)
            else:
                here = contextvars.copy_context()
                await asyncio.get_running_loop().run_in_executor(
                    self._pool, here.run, job.execute, ctx, params
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            metrics.failures += 1
            metrics.consecutive_failures += 1
            metrics.last_error = repr(exc)[:500]
            logger.warning("实例任务 %s 这一轮失败", job.type, exc_info=True)
        else:
            metrics.consecutive_failures = 0
            metrics.last_error = None
            metrics.last_success_at = datetime.now(UTC)
