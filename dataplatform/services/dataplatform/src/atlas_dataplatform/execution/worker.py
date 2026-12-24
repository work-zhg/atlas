"""Worker：执行循环。领一条 → 开临时块 → 算 → 检查 → 换上 → 记结果，一路续租约。

续租和干活是两个协程：续租发现租约丢了，就取消干活的那个，自己的结果作废。
★ 租约丢了、停机，都不清理现场（临时块、Pod）：接手的人可能正接着用。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Mapping

from ..alerts import AlertKind, Alerts
from ..catalog import CatalogService, TaskDef, TaskGraph, TaskKind
from ..db.session import Sessions
from ..release import CheckReport, Filled, ReleaseService
from ..runs import FailureKind, Lease, LeaseLost, RunQueue
from ..runs.queue import LEASE_S, RENEW_EVERY_S
from ..warehouse import Staging
from .executor import Progress, TaskExecutor, TaskFailure, Work, failure_of

__all__ = ["Worker"]

logger = logging.getLogger(__name__)

IDLE_S = 2.0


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
        self._executors = executors
        self._stall_after = stall_after_s
        self._idle = idle_s
        self._renew_every = renew_every_s
        self._active: set[asyncio.Task[None]] = set()
        self._stopping = asyncio.Event()

    # ───────────────────────────── 循环

    async def run_forever(self) -> None:
        while not self._stopping.is_set():
            try:
                await self.take()
            except Exception:
                logger.exception("领任务没成，过一会儿再领")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stopping.wait(), self._idle)

    async def take(self) -> int:
        """领几条，各起一个协程去做。返回领到几条。"""
        leases = await self._queue.claim(self.name, self._slots - len(self._active))
        if leases:
            graph = await self._catalog.graph()
            for lease in leases:
                task = asyncio.create_task(self.carry(lease, graph))
                self._active.add(task)
                task.add_done_callback(self._active.discard)
        return len(leases)

    async def drain(self, grace_s: float) -> None:
        """停机：不再领新的，手上的等一会儿，等不完就交还，别的执行器马上接手。"""
        self._stopping.set()
        active = set(self._active)
        if active:
            _, late = await asyncio.wait(active, timeout=grace_s)
            for task in late:
                task.cancel()
            await asyncio.gather(*active, return_exceptions=True)

    async def idle(self) -> None:
        """等手上的都做完（测试用）。"""
        while self._active:
            batch = set(self._active)
            await asyncio.gather(*batch, return_exceptions=True)
            # 都已经做完时 gather 不让出事件循环，移除任务的回调没机会跑：自己移，免得空转
            self._active.difference_update(batch)

    # ───────────────────────────── 带一条到尾

    async def carry(self, lease: Lease, graph: TaskGraph) -> None:
        job = asyncio.create_task(self._do(lease, graph))
        keeper = asyncio.create_task(self._keep_alive(lease, job))
        try:
            (result,) = await asyncio.shield(asyncio.gather(job, return_exceptions=True))
            if isinstance(result, Exception):
                # 连结果都记不进元数据库：租约到期后别人会接手
                logger.error("%s 的结果没记上", lease.tag, exc_info=result)
        except asyncio.CancelledError:
            # 停机：把活停下来，租约交还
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
                    # 元数据库一直连不上：租约多半已经到期，别人可能接走了
                    job.cancel()
                    return

    async def _do(self, lease: Lease, graph: TaskGraph) -> None:
        task = graph.tasks.get(lease.task_uuid)
        try:
            if task is None:
                raise TaskFailure(FailureKind.CONFIG, "这个任务已经从目录里撤掉了")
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
            stall_after_s=self._stall_after(),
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
            # ★ 先把名字记进运行表，再去开：开完没记就挂了的话，没人知道有这么一块
            await self._queue.note(lease, staging=staging.name)
            await self._releases.stage(staging)
            filled = await executor.fill(Work(task, lease, staging, progress))
        report, rows = await self._check(lease, task, graph, staging, filled)
        if report.blocked:
            raise TaskFailure(FailureKind.CHECK, f"检查没过，没有换上去：{report.describe()}")
        read = max(filled.source_rows) if filled.source_rows else None
        await self._queue.begin_publish(
            lease, rows_read=read, rows_written=rows, borrowed_from=filled.borrowed_from
        )
        await self._releases.publish(staging, report)
        await self._finish(lease, task, read, rows, filled.borrowed_from)
        # 逐个：只有「波动」一项会提醒，最多一条
        for w in report.warnings:
            await self._alerts.add(
                AlertKind.FLUCTUATION,
                f"{lease.biz_date} {w.message}，已照常发布",
                dedupe_key=f"{lease.tag}:{w.code}",
                biz_date=lease.biz_date,
                batch_uuid=lease.batch_uuid,
            )

    async def _finish_publish(self, lease: Lease, task: TaskDef) -> bool:
        """上一次检查已经过了、正在换上去的时候断的：临时块还在就接着换，不在就是换好了。"""
        prior = lease.prior
        if prior is None or not prior.publishing or not prior.staging:
            return False
        await self._releases.swap(Staging(task.table.spec(), lease.biz_date, prior.staging))
        rows = await self._releases.rows_of(task.table, lease.biz_date)
        if rows != prior.rows_written:
            return False  # 对不上当时检查过的行数：不冒险，从头再来
        await self._finish(lease, task, prior.rows_read, rows, prior.borrowed_from)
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
                        FailureKind.CONFIG, f"总额对账要用的 {rule.upstream} 不在目录里"
                    )
                totals.append((rule, upstream.table))
        return await self._releases.check(
            task.table,
            staging,
            filled,
            totals,
            run_uuid=lease.run_uuid,
            attempt_no=lease.attempt_no,
        )

    async def _finish(
        self, lease: Lease, task: TaskDef, read: int | None, rows: int, borrowed: object
    ) -> None:
        """「运行成功」和「这一天是哪次运行的结果」在同一个事务里记。"""
        async with self._sessions() as s, s.begin():
            await self._queue.finish(s, lease, rows_read=read, rows_written=rows)
            await self._releases.register(
                s,
                task.table,
                lease.biz_date,
                run_uuid=lease.run_uuid,
                rows=rows,
                borrowed_from=borrowed,  # type: ignore[arg-type]
            )
        logger.info("%s %s 发布了，%s 行", task.code, lease.biz_date, rows)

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
