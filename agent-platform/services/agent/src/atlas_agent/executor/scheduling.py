from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_base import background, current_context
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..capacity import CapacityService
from ..redisx import shared_events_redis
from ..repositories.run import LeaseLost
from ..repositories.run_queue import RunQueue
from ..settings import Settings
from ..stream.relay import EventRelay
from .continuation import Continuation, Readiness
from .segment import SegmentExecution, SegmentOutcome
from .titling import TitleWriter

logger = logging.getLogger(__name__)

RECOVERY_PAGE = 10
CLICKS_TOGETHER_S = 2.0


@dataclass
class ExecutionSlot:
    task: asyncio.Task[None] | None = None
    thread_id: UUID | None = None
    settled: bool = False
    lost: bool = False
    drain: bool = False
    cli: bool = False
    tenant: UUID | None = None
    renewed_at: float = field(default_factory=time.monotonic)

    def stop_lost(self) -> None:
        self.lost = True
        if self.task is not None:
            self.task.cancel()


class SlotAdmission:
    def __init__(self, max_concurrent: int | Callable[[], int]) -> None:
        self._limit = max_concurrent if callable(max_concurrent) else (lambda: max_concurrent)
        self._used = 0
        self._closed = False

    @property
    def max_concurrent(self) -> int:
        return self._limit()

    @property
    def free(self) -> int:
        return 0 if self._closed else max(self.max_concurrent - self._used, 0)

    def reserve(self) -> bool:
        if self.free <= 0:
            return False
        self._used += 1
        return True

    def release(self) -> None:
        self._used = max(self._used - 1, 0)

    def close(self) -> None:
        self._closed = True


class Drainer:
    def __init__(
        self, admission: SlotAdmission, slots: dict[UUID, ExecutionSlot], *, timeout_s: float
    ) -> None:
        self._admission = admission
        self._slots = slots
        self.timeout_s = timeout_s
        self.started = False
        self._task: asyncio.Task[None] | None = None

    async def drain(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._drain(), name="run-drain")
        await asyncio.shield(self._task)

    async def _drain(self) -> None:
        self.started = True
        self._admission.close()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout_s
        announced = False
        while running := [s for s in self._slots.values() if s.task and not s.task.done()]:
            if not announced:
                logger.info("停机：交接 %d 个在跑的 run", len(running))
                announced = True
            for slot in running:
                if not slot.drain:
                    slot.drain = True
                    if slot.cli and slot.task is not None:
                        slot.task.cancel()
            tasks = [s.task for s in running if s.task is not None]
            remaining = deadline - loop.time()
            if remaining <= 0:
                logger.warning("%d 个 run 没等到安全点，中止后交接", len(tasks))
                for task in tasks:
                    task.cancel()
                await asyncio.wait(tasks, timeout=10)
                return
            await asyncio.wait(tasks, timeout=remaining)


class Aside:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()
        self._waking: dict[UUID, asyncio.Task[None]] = {}

    def start(self, work: Coroutine[Any, Any, None], *, name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def wake_soon(self, run_id: UUID, wake: Callable[[], Coroutine[Any, Any, None]]) -> None:
        async def later() -> None:
            await asyncio.sleep(CLICKS_TOGETHER_S)
            self._waking.pop(run_id, None)
            await wake()

        self.calm(run_id)
        self._waking[run_id] = self.start(later(), name=f"wake:{run_id}")

    def calm(self, run_id: UUID) -> None:
        if (waiting := self._waking.pop(run_id, None)) is not None:
            waiting.cancel()

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class RunWorker:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        instance: str,
        segment: SegmentExecution,
        continuation: Continuation,
        model_builder: Any = None,
        titles: TitleWriter | None = None,
        capacity: CapacityService | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._capacity = capacity
        self._settings = settings
        self._segment = segment
        self._continuation = continuation
        self._build_model = model_builder
        self._titles = titles
        self._aside = Aside()
        self._instance = instance
        self.executes = settings.server_role != "api"
        self.admission = SlotAdmission(
            (lambda: settings.max_concurrent_runs) if self.executes else 0
        )
        self._slots: dict[UUID, ExecutionSlot] = {}
        self.drainer = Drainer(self.admission, self._slots, timeout_s=settings.drain_timeout_s)
        self.recovery = RecoveryJob(self, sessionmaker, settings, continuation)
        self.renewer = LeaseRenewer(self, sessionmaker, settings, instance=instance)

    @property
    def model_builder(self) -> Any:
        return self._build_model

    @property
    def draining(self) -> bool:
        return self.drainer.started

    async def dispatch(self, run_id: UUID) -> None:
        await self.try_take(run_id)

    async def try_take(self, run_id: UUID) -> bool:
        if not self.admission.reserve():
            return False
        try:
            limits = await self._capacity.limits() if self._capacity is not None else None
            async with self._sessionmaker() as session:
                taken = await RunQueue(session).take(
                    run_id, owner=self._instance, lease_s=self._settings.run_lease_s
                )
                if taken is not None and self._capacity is not None and limits is not None:
                    admission = await self._capacity.admit_run(session, run_id, limits)
                    if not admission.allowed:
                        await session.rollback()
                        logger.info("run %s 暂不开跑：%s", run_id, admission.message)
                        taken = None
                if taken is not None:
                    await session.commit()
        except asyncio.CancelledError:
            self.admission.release()
            raise
        except Exception:
            self.admission.release()
            logger.warning("抢 run %s 的锁失败", run_id, exc_info=True)
            return False
        if taken is None:
            self.admission.release()
            return False
        if taken.takeover is not None:
            logger.warning("接管 run %s（%s）", run_id, taken.takeover)
        self._start(run_id, taken.takeover)
        return True

    async def cancel(self, run_id: UUID) -> None:
        await EventRelay(shared_events_redis()).request_cancel(run_id)

        await self._continuation.cancellation.settle(run_id)

    async def resume_if_ready(self, run_id: UUID) -> bool:
        if not await self._continuation.resume_if_ready(run_id):
            return False
        await self.try_take(run_id)
        return True

    async def decided(self, run_id: UUID, approval_id: UUID) -> None:
        readiness = await self._continuation.readiness(run_id)
        if readiness is Readiness.FULLY:
            self._aside.calm(run_id)
            await self.resume_if_ready(run_id)
        elif readiness is Readiness.PARTLY:
            self._aside.wake_soon(run_id, lambda: self._wake(run_id))

    async def _wake(self, run_id: UUID) -> None:
        try:
            await self.resume_if_ready(run_id)
        except Exception:
            logger.warning("run %s 点完允许以后没叫醒，留给兜底任务", run_id, exc_info=True)

    async def shutdown(self) -> None:
        await self.drain()
        await self._aside.close()

    def has_free_slot(self) -> bool:
        return self.admission.free > 0

    def live_slots(self) -> dict[UUID, ExecutionSlot]:
        return {rid: s for rid, s in self._slots.items() if not s.settled and not s.lost}

    def _start(self, run_id: UUID, takeover: str | None) -> None:
        tenant = TenantScope.require()
        old = self._slots.get(run_id)
        if old is not None and not old.settled and old.task and not old.task.done():
            old.stop_lost()

        here = current_context()
        caused_by = (here.caused_by or here.request_id) if here else ""
        slot = ExecutionSlot(drain=self.drainer.started, tenant=tenant)
        slot.task = asyncio.create_task(
            self._guarded(run_id, slot, tenant, takeover, caused_by),
            name=f"run:{run_id}",
            context=contextvars.Context(),
        )
        self._slots[run_id] = slot

        def _forget(_t: asyncio.Task[None]) -> None:
            if self._slots.get(run_id) is slot:
                self._slots.pop(run_id, None)

        slot.task.add_done_callback(_forget)

    async def _guarded(
        self,
        run_id: UUID,
        slot: ExecutionSlot,
        tenant: UUID,
        takeover: str | None = None,
        caused_by: str = "",
    ) -> None:
        with TenantScope.enter(tenant), background(f"run:{run_id}", caused_by=caused_by):
            await self._guarded_in_tenant(run_id, slot, takeover)

    async def _guarded_in_tenant(
        self, run_id: UUID, slot: ExecutionSlot, takeover: str | None
    ) -> None:
        outcome: SegmentOutcome | None = None
        try:
            outcome = await self._segment.run(run_id, slot, takeover)
        except asyncio.CancelledError:
            if not slot.lost and not slot.settled:
                await self._hand_off(run_id)
        except LeaseLost:
            slot.lost = True
            logger.warning("run %s 的租约已被别的实例抢走，本实例的这一段作废", run_id)
        except Exception:
            logger.exception("run %s 执行时发生未捕获异常", run_id)
            if not slot.lost:
                with contextlib.suppress(Exception):
                    await self._segment.force_fail(run_id)
        finally:
            self.admission.release()
        if outcome is not None:
            await self._follow(run_id, outcome)

    async def _follow(self, run_id: UUID, outcome: SegmentOutcome) -> None:
        if outcome.untitled is not None and self._titles is not None:
            self._aside.start(self._titles.write(outcome.untitled), name=f"title:{run_id}")
        try:
            if outcome.kind == "handed_off":
                await self._hand_off(run_id)
            elif outcome.kind == "suspended":
                if not await self._continuation.settle_if_cancelled(run_id):
                    await self.resume_if_ready(run_id)
            elif outcome.parent_to_resume is not None:
                await self.resume_if_ready(outcome.parent_to_resume)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("run %s 一段结束后续跑失败，留给兜底任务", run_id, exc_info=True)

    async def _hand_off(self, run_id: UUID) -> None:
        try:
            async with self._sessionmaker() as session:
                released = await RunQueue(session).release(run_id, owner=self._instance)
                await session.commit()
        except Exception:
            logger.warning("run %s 交接失败，等租约过期接管", run_id, exc_info=True)
            return
        if released:
            logger.info("run %s 已交接", run_id)

    async def drain(self) -> None:
        await self.drainer.drain()


class RecoveryJob(Job):
    type = "agent.run_recovery"
    description = "兜底 run"

    def __init__(
        self,
        worker: RunWorker,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        continuation: Continuation,
    ) -> None:
        self._worker = worker
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._continuation = continuation

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        if not self._worker.has_free_slot():
            return
        taken = await self._take_orphans() + await self._resume_suspended()
        if taken:
            logger.info("兜底：本实例接下 %d 个 run", taken)

    async def _take_orphans(self) -> int:
        taken = 0
        after = 0
        while self._worker.has_free_slot():
            with TenantScope.system(SystemReason.SWEEP):
                async with self._sessionmaker() as session:
                    page = await RunQueue(session).candidates(
                        after_id=after,
                        limit=RECOVERY_PAGE,
                        queued_for_s=self._settings.run_recovery_queued_s,
                    )
            if not page:
                break
            for candidate in page:  # 逐个：抢锁，抢到一个就跑一个；槽满了就停
                after = candidate.id
                if not self._worker.has_free_slot():
                    break
                with TenantScope.enter(candidate.tenant_uuid):
                    if await self._worker.try_take(candidate.run_uuid):
                        taken += 1
        return taken

    async def _resume_suspended(self) -> int:
        resumed = 0
        after = 0
        while self._worker.has_free_slot():
            with TenantScope.system(SystemReason.SWEEP):
                page = await self._continuation.suspended_candidates(
                    after_id=after, limit=RECOVERY_PAGE
                )
            if not page:
                break
            # 逐个：每条各自抢租约，抢到才续跑；空位用完就停
            for candidate in page:
                after = candidate.id
                if not self._worker.has_free_slot():
                    break
                with TenantScope.enter(candidate.tenant_uuid):
                    if await self._worker.resume_if_ready(candidate.run_uuid):
                        resumed += 1
        return resumed


class LeaseRenewer(Job):
    type = "agent.run_lease_renewer"
    description = "续租 run"

    def __init__(
        self,
        worker: RunWorker,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        instance: str,
    ) -> None:
        self._worker = worker
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._instance = instance

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        live = self._worker.live_slots()
        if not live:
            return
        asked_at = time.monotonic()
        try:
            async with asyncio.timeout(self._settings.run_lease_s / 3):
                held = await self._renew(list(live))
        except Exception as exc:
            logger.warning("续不上租约：%r", exc)
            self._stop_before_expiry(live)
            return
        mine: dict[UUID, UUID] = {}
        for run_id, slot in live.items():
            if slot.settled:
                continue
            if run_id not in held:
                logger.warning("run %s 的租约已被别的实例抢走，停止本地执行", run_id)
                slot.stop_lost()
                continue
            slot.renewed_at = asked_at
            if slot.thread_id is not None:
                mine[slot.thread_id] = run_id
        relay = EventRelay(shared_events_redis())
        with contextlib.suppress(Exception):
            await relay.renew_thread_locks(mine, ttl_s=self._settings.run_lease_s)
            await relay.renew_cancels(mine.values())

    async def _renew(self, run_ids: list[UUID]) -> set[UUID]:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessionmaker() as session:
                held = await RunQueue(session).renew(
                    run_ids, owner=self._instance, lease_s=self._settings.run_lease_s
                )
                await session.commit()
                return held

    def _stop_before_expiry(self, live: dict[UUID, ExecutionSlot]) -> None:
        lease_s = self._settings.run_lease_s
        latest = time.monotonic() - lease_s * 2 / 3
        for run_id, slot in live.items():
            if not slot.settled and slot.renewed_at <= latest:
                logger.warning("run %s 的租约快到期了还续不上，先停下，等库恢复再接手", run_id)
                slot.stop_lost()
