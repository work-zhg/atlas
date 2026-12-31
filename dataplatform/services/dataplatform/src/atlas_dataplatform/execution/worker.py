from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Mapping

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import CatalogService, TaskDef, TaskGraph, TaskKind
from ..db.session import Sessions
from ..i18n import t
from ..release import CheckReport, Filled, ReleaseService
from ..runs import FailureKind, Lease, LeaseLost, RunQueue
from ..runs.queue import LEASE_S, RENEW_EVERY_S
from ..warehouse import Staging
from .executor import Progress, TaskExecutor, TaskFailure, Work, failure_of

__all__ = ["Worker"]

logger = logging.getLogger(__name__)

IDLE_S = 2.0
LIVE_STALL_S = 180.0


class Worker:
    def __init__(
        self,
        sessions: Sessions,
        *,
        name: str,
        slots: int,
        catalog: CatalogService,
        queue: RunQueue,
        releases: ReleaseService,
        alerts: Alerts,
        calendar: BizCalendar,
        executors: Mapping[TaskKind, TaskExecutor],
        stall_after_s: Callable[[], float],
        idle_s: float = IDLE_S,
        renew_every_s: float = RENEW_EVERY_S,
    ) -> None:
        self._sessions = sessions
        self.name = name
        self._slots = slots
        self._catalog = catalog
        self._queue = queue
        self._releases = releases
        self._alerts = alerts
        self._calendar = calendar
        self._executors = executors
        self._stall_after = stall_after_s
        self._idle = idle_s
        self._renew_every = renew_every_s
        self._active: set[asyncio.Task[None]] = set()
        self._stopping = asyncio.Event()

    async def run_forever(self) -> None:
        while not self._stopping.is_set():
            try:
                await self.take()
            except Exception:
                logger.exception("领任务没成，过一会儿再领")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stopping.wait(), self._idle)

    async def take(self) -> int:
        leases = await self._queue.claim(self.name, self._slots - len(self._active))
        if leases:
            graph = await self._catalog.graph()
            for lease in leases:
                task = asyncio.create_task(self.carry(lease, graph))
                self._active.add(task)
                task.add_done_callback(self._active.discard)
        return len(leases)

    async def drain(self, grace_s: float) -> None:
        self._stopping.set()
        active = set(self._active)
        if active:
            _, late = await asyncio.wait(active, timeout=grace_s)
            for task in late:
                task.cancel()
            await asyncio.gather(*active, return_exceptions=True)

    async def idle(self) -> None:
        while self._active:
            batch = set(self._active)
            await asyncio.gather(*batch, return_exceptions=True)
            self._active.difference_update(batch)

    async def carry(self, lease: Lease, graph: TaskGraph) -> None:
        job = asyncio.create_task(self._do(lease, graph))
        keeper = asyncio.create_task(self._keep_alive(lease, job))
        try:
            (result,) = await asyncio.shield(asyncio.gather(job, return_exceptions=True))
            if isinstance(result, Exception):
                logger.error("%s 的结果没记上", lease.tag, exc_info=result)
        except asyncio.CancelledError:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            with contextlib.suppress(LeaseLost):
                await self._queue.give_back(lease)
            raise
        finally:
            keeper.cancel()
            await asyncio.gather(keeper, return_exceptions=True)

    async def _keep_alive(self, lease: Lease, job: asyncio.Task[None]) -> None:
        held_until = time.monotonic() + LEASE_S
        while True:
            await asyncio.sleep(self._renew_every)
            started = time.monotonic()
            try:
                await self._queue.renew(lease)
                held_until = started + LEASE_S
            except LeaseLost:
                logger.warning("%s 已经被别人接走，停手", lease.tag)
                job.cancel()
                return
            except Exception:
                logger.exception("%s 续租没成", lease.tag)
                if time.monotonic() >= held_until:
                    job.cancel()
                    return

    async def _do(self, lease: Lease, graph: TaskGraph) -> None:
        task = graph.tasks.get(lease.task_uuid)
        try:
            if task is None:
                raise TaskFailure(FailureKind.CONFIG, t("run.taskOffline"))
            await self._attempt(lease, task, graph)
        except LeaseLost:
            logger.warning("%s 已经被别人接走，结果作废", lease.tag)
        except Exception as exc:
            failure = failure_of(exc)
            if failure is not exc and failure.kind is FailureKind.TRANSIENT:
                logger.exception("%s 没做成", lease.tag)
            await self._failed(lease, task, failure)

    async def _attempt(self, lease: Lease, task: TaskDef, graph: TaskGraph) -> None:
        if await self._finish_publish(lease, task):
            return
        executor = self._executors[task.kind]
        progress = Progress(
            lambda rows: self._queue.progress(lease, rows_written=rows),
            stall_after_s=min(self._stall_after(), LIVE_STALL_S)
            if lease.live
            else self._stall_after(),
        )
        filled: Filled | None = None
        staging: Staging | None = None
        prior = lease.prior
        if prior is not None and not prior.publishing:
            old = Staging(task.table.spec(), lease.biz_date, prior.staging or "")
            filled = await executor.takeover(Work(task, lease, old, progress), prior)
            staging = old if filled is not None else None
        if filled is None or staging is None:
            staging = self._releases.staging(task.table, lease.biz_date, lease.tag)
            await self._queue.note(lease, staging=staging.name)
            filled = await executor.fill(Work(task, lease, staging, progress))
        if filled.kept is not None:
            await self._finish(lease, task, _read(filled), filled.kept.rows, filled)
            return
        report, rows = await self._check(lease, task, graph, staging, filled)
        if report.blocked:
            raise TaskFailure(FailureKind.CHECK, t("check.blocked", problems=report.describe()))
        read = _read(filled)
        await self._queue.begin_publish(
            lease, rows_read=read, rows_written=rows, borrowed_from=filled.borrowed_from
        )
        await self._releases.publish(staging, report)
        await self._finish(lease, task, read, rows, filled)
        # 逐个：只有「波动」一项会提醒，最多一条
        for w in report.warnings:
            await self._alerts.add(
                AlertKind.FLUCTUATION,
                t("alert.published", biz_date=lease.biz_date, message=w.message),
                dedupe_key=f"{lease.tag}:{w.code}",
                biz_date=lease.biz_date,
                batch_uuid=lease.batch_uuid,
            )

    async def _finish_publish(self, lease: Lease, task: TaskDef) -> bool:
        prior = lease.prior
        if prior is None or not prior.publishing or not prior.staging:
            return False
        await self._releases.swap(Staging(task.table.spec(), lease.biz_date, prior.staging))
        rows = await self._releases.rows_of(task.table, lease.biz_date)
        if rows != prior.rows_written:
            return False
        filled = Filled(borrowed_from=prior.borrowed_from)
        await self._finish(lease, task, prior.rows_read, rows, filled)
        return True

    async def _check(
        self, lease: Lease, task: TaskDef, graph: TaskGraph, staging: Staging, filled: Filled
    ) -> tuple[CheckReport, int]:
        totals = []
        if task.kind is TaskKind.TRANSFORM:
            for rule in self._catalog.definition(task.code).totals:
                upstream = graph.by_code(rule.upstream)
                if upstream is None:
                    raise TaskFailure(
                        FailureKind.CONFIG, t("check.noUpstream", upstream=rule.upstream)
                    )
                totals.append((rule, upstream.table))
        return await self._releases.check(
            task.table,
            staging,
            filled,
            totals,
            run_uuid=lease.run_uuid,
            attempt_no=lease.attempt_no,
            live=lease.live,
        )

    async def _finish(
        self, lease: Lease, task: TaskDef, read: int | None, rows: int, filled: Filled
    ) -> None:
        async with self._sessions() as s, s.begin():
            await self._queue.finish(
                s, lease, rows_read=read, rows_written=0 if filled.kept else rows
            )
            await self._releases.register(
                s,
                task.table,
                lease.biz_date,
                run_uuid=lease.run_uuid,
                rows=rows,
                borrowed_from=filled.borrowed_from,
                data_until=self._calendar.data_until(lease.biz_date, lease.opened_at),
                settled=not lease.live,
                source_mark=filled.source_mark,
            )
        done = "没有变化，沿用上一版" if filled.kept else "发布了"
        logger.info("%s %s %s，%s 行", task.code, lease.biz_date, done, rows)

    async def _failed(self, lease: Lease, task: TaskDef | None, failure: TaskFailure) -> None:
        copied = task is not None and self._executors[task.kind].copies
        try:
            again = await self._queue.fail(lease, failure.kind, failure.message, copied=copied)
        except LeaseLost:
            return
        logger.warning(
            "%s %s 失败（%s，%s）：%s",
            task.code if task else lease.task_uuid,
            lease.biz_date,
            failure.kind.value,
            "过一会儿自动重试" if again else "不再自动重试",
            failure.message,
        )
        if task is not None:
            staging = self._releases.staging(task.table, lease.biz_date, lease.tag)
            try:
                await self._releases.abandon(staging)
            except Exception as exc:
                logger.info("临时块 %s 没丢掉，等定时清理：%s", staging.name, exc)


def _read(filled: Filled) -> int | None:
    return max(filled.source_rows) if filled.source_rows else None
