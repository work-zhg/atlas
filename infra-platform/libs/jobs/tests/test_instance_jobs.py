from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from typing import ClassVar

import pytest
from atlas_base import current_context
from atlas_jobs import InstanceMetrics, InstanceReport, Job, JobContext, JobScheduler, NoParams
from pydantic import BaseModel


class Counting(Job):
    type = "test.counting"

    def __init__(self) -> None:
        self.calls: list[JobContext] = []

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        self.calls.append(ctx)


async def _until(ok, *, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not ok():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("等不到期望的状态")
        await asyncio.sleep(0.01)


async def test_runs_every_interval_until_stopped() -> None:
    job = Counting()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02)
    jobs.start()
    await _until(lambda: len(job.calls) >= 3)
    await jobs.stop()
    stopped_at = len(job.calls)
    await asyncio.sleep(0.08)

    assert len(job.calls) == stopped_at, "stop 之后还在跑"
    assert all(c.job_name == "test.counting" and c.still_held() for c in job.calls)
    [metrics] = jobs.metrics()
    assert metrics.runs == stopped_at and metrics.failures == 0
    assert metrics.last_started_at is not None and metrics.last_duration_s is not None


async def test_a_failing_round_does_not_stop_the_loop() -> None:
    class Flaky(Job):
        type = "test.flaky"

        def __init__(self) -> None:
            self.calls = 0

        async def execute(self, ctx: JobContext, params: NoParams) -> None:
            self.calls += 1
            if self.calls <= 2:
                raise RuntimeError(f"第 {self.calls} 轮失败")

    job = Flaky()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02)
    jobs.start()
    await _until(lambda: jobs.metrics()[0].consecutive_failures == 2)
    assert "第 2 轮失败" in (jobs.metrics()[0].last_error or "")
    await _until(lambda: job.calls >= 4)
    await jobs.stop()

    [metrics] = jobs.metrics()
    assert metrics.failures == 2
    assert metrics.consecutive_failures == 0 and metrics.last_error is None, "成功一次就该清零"


async def test_a_slow_round_is_not_overlapped() -> None:
    class Slow(Job):
        type = "test.slow"

        def __init__(self) -> None:
            self.running = 0
            self.peak = 0
            self.calls = 0

        async def execute(self, ctx: JobContext, params: NoParams) -> None:
            self.running += 1
            self.peak = max(self.peak, self.running)
            await asyncio.sleep(0.05)
            self.running -= 1
            self.calls += 1

    job = Slow()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.01)
    jobs.start()
    await _until(lambda: job.calls >= 3)
    await jobs.stop()
    assert job.peak == 1


async def test_a_sync_job_runs_off_the_event_loop_thread() -> None:
    class Blocking(Job):
        type = "test.blocking"

        def __init__(self) -> None:
            self.threads: list[str] = []

        def execute(self, ctx: JobContext, params: NoParams) -> None:
            self.threads.append(threading.current_thread().name)

    job = Blocking()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02)
    jobs.start()
    await _until(lambda: len(job.threads) >= 2)
    await jobs.stop()
    assert all(name.startswith("atlas-jobs") for name in job.threads), job.threads


async def test_execute_gets_the_declared_params_with_defaults() -> None:
    class PageParams(BaseModel):
        page: int = 10

    class WithParams(Job):
        type = "test.params"
        Params = PageParams

        def __init__(self) -> None:
            self.seen: list[int] = []

        async def execute(self, ctx: JobContext, params: PageParams) -> None:
            self.seen.append(params.page)

    job = WithParams()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02)
    jobs.start()
    await _until(lambda: bool(job.seen))
    await jobs.stop()
    assert job.seen[0] == 10


def test_registration_is_checked() -> None:
    jobs = JobScheduler()
    jobs.register(Counting(), scope="instance", every=10, jitter=3)
    with pytest.raises(ValueError, match="重复"):
        jobs.register(Counting(), scope="instance", every=10)
    with pytest.raises(ValueError, match="抖动"):
        JobScheduler().register(Counting(), scope="instance", every=1, jitter=1)
    with pytest.raises(ValueError, match="间隔"):
        JobScheduler().register(Counting(), scope="instance", every=0)

    class Nameless(Job):
        async def execute(self, ctx: JobContext, params: NoParams) -> None: ...

    with pytest.raises(ValueError, match="type"):
        JobScheduler().register(Nameless(), scope="instance", every=1)


async def test_cannot_register_after_start() -> None:
    jobs = JobScheduler()
    jobs.register(Counting(), scope="instance", every=10)
    jobs.start()
    try:
        with pytest.raises(RuntimeError):
            jobs.register(Counting(), scope="instance", every=10)
    finally:
        await jobs.stop()


async def test_metrics_show_the_round_in_progress_and_the_next_one() -> None:
    gate = asyncio.Event()

    class Gated(Job):
        type = "test.gated"
        description = "等放行的任务"

        async def execute(self, ctx: JobContext, params: NoParams) -> None:
            await gate.wait()

    jobs = JobScheduler()
    jobs.register(Gated(), scope="instance", every=0.02, jitter=0.01)
    jobs.start()
    try:
        await _until(lambda: jobs.metrics()[0].running)
        [m] = jobs.metrics()
        assert m.next_fire_at is None, "正在跑时下一轮还没排"
        assert (m.description, m.every, m.jitter) == ("等放行的任务", 0.02, 0.01)
        gate.set()
        await _until(
            lambda: not jobs.metrics()[0].running and jobs.metrics()[0].next_fire_at is not None
        )
        [m] = jobs.metrics()
        assert m.runs >= 1 and m.last_finished_at is not None
        assert m.next_fire_at > m.last_finished_at  # type: ignore[operator]
    finally:
        await jobs.stop()


async def test_routes_list_this_instance_and_ask_the_guard() -> None:
    from atlas_jobs import JobRoutes
    from fastapi import FastAPI, HTTPException, Request
    from httpx import ASGITransport, AsyncClient

    class Guard:
        async def view(self, request: Request) -> str:
            if request.headers.get("x-user") != "admin":
                raise HTTPException(403, "没有权限")
            return "admin"

    job = Counting()
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02, jitter=0.005)
    app = FastAPI()
    app.include_router(JobRoutes(jobs, Guard(), prefix="/v1/jobs").router)
    jobs.start()
    try:
        await _until(lambda: len(job.calls) >= 1)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            assert (await client.get("/v1/jobs")).status_code == 403
            res = await client.get("/v1/jobs", headers={"x-user": "admin"})
    finally:
        await jobs.stop()

    assert res.status_code == 200
    body = res.json()
    assert body["instance"] == jobs.instance == body["instances"][0]["instance"]
    [item] = body["jobs"]
    assert body["instances"][0]["jobs"] == [item]
    assert item["type"] == "test.counting" and item["scope"] == "instance"
    assert (item["every"], item["jitter"]) == (0.02, 0.005)
    assert item["runs"] >= 1 and item["failures"] == 0 and item["last_started_at"]


class Board:
    def __init__(self) -> None:
        self.rows: dict[str, InstanceReport] = {}
        self.down = False

    async def report(self, instance: str, jobs: list[InstanceMetrics]) -> None:
        if self.down:
            raise ConnectionError("状态板连不上")
        self.rows[instance] = InstanceReport(instance, datetime.now(UTC), jobs)

    async def withdraw(self, instance: str) -> None:
        if self.down:
            raise ConnectionError("状态板连不上")
        self.rows.pop(instance, None)

    async def reports(self) -> list[InstanceReport]:
        return list(self.rows.values())


async def test_board_shows_every_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas_jobs.scheduler.REPORT_EVERY_S", 2.01)
    monkeypatch.setattr("random.Random.uniform", lambda self, a, b: a)
    board = Board()
    a, b = JobScheduler(instance="pod-a"), JobScheduler(instance="pod-b")
    for jobs in (a, b):
        jobs.register(Counting(), scope="instance", every=0.02)
        jobs.share(board)
        jobs.start()
    try:
        await _until(lambda: len(board.rows) == 2 and board.rows["pod-b"].jobs[0].runs >= 1)
        reports = await a.reports()
        assert [r.instance for r in reports] == ["pod-a", "pod-b"]
        assert [m.type for r in reports for m in r.jobs] == ["test.counting"] * 2, (
            "上报这件事本身不列出来"
        )
        assert reports[0].jobs[0].runs == a.metrics()[0].runs
        await b.stop()
        assert [r.instance for r in await a.reports()] == ["pod-a"]
    finally:
        await a.stop()
        await b.stop()
    assert not board.rows


async def test_board_failure_does_not_touch_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas_jobs.scheduler.REPORT_EVERY_S", 2.01)
    monkeypatch.setattr("random.Random.uniform", lambda self, a, b: a)
    board, job = Board(), Counting()
    board.down = True
    jobs = JobScheduler()
    jobs.register(job, scope="instance", every=0.02)
    jobs.share(board)
    jobs.start()
    await _until(lambda: len(job.calls) >= 3)
    assert jobs.metrics()[0].failures == 0
    await jobs.stop()


async def test_board_must_be_attached_before_start() -> None:
    jobs = JobScheduler()
    jobs.start()
    with pytest.raises(RuntimeError, match="已经启动"):
        jobs.share(Board())
    await jobs.stop()


async def test_each_round_has_its_own_request_id() -> None:
    seen: list[tuple[str, str]] = []

    def note() -> None:
        here = current_context()
        assert here is not None
        seen.append((here.request_id, here.task))

    class InLoop(Job):
        type: ClassVar[str] = "demo.async"

        async def execute(self, ctx: JobContext, params: NoParams) -> None:
            note()

    class InThread(Job):
        type: ClassVar[str] = "demo.sync"

        def execute(self, ctx: JobContext, params: NoParams) -> None:
            note()

    jobs = JobScheduler()
    jobs.register(InLoop(), scope="instance", every=0.01)
    jobs.register(InThread(), scope="instance", every=0.01)
    jobs.start()
    try:
        await asyncio.sleep(0.2)
    finally:
        await jobs.stop()
    assert {task for _, task in seen} == {"job:demo.async", "job:demo.sync"}
    assert len({rid for rid, _ in seen}) == len(seen) > 2
    assert all(m.last_success_at is not None for m in jobs.metrics() or [])


async def test_a_long_interval_still_runs_soon_after_start() -> None:
    from atlas_jobs.instance import FIRST_RUN_S, InstanceRunner
    from atlas_jobs.registry import InstanceJob

    entry = InstanceJob(Counting(), every=86_400.0, jitter=0.0)
    runner = InstanceRunner([entry])
    low, high = FIRST_RUN_S
    assert all(low <= runner._first_delay(entry) <= high for _ in range(50))
    assert runner._delay(entry) == 86_400.0
    short = InstanceJob(Counting(), every=5.0, jitter=0.0)
    assert runner._first_delay(short) == 5.0
