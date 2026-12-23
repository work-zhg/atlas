"""SyncExecutor：把业务库导出视图里的一天搬进原始库的临时块。

按天追加的    数一遍源头 → 起 Pod 搬 → 再数一遍
快照          最近一天：读现在的整张表。过去的日期：业务库里已经查不到那天的样子，从手上已有的
              几份里拿最合适的一份复制成那一天，并在发布记录里写明借的是哪天
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from atlas_kube import KubeError

from ..calendar import BizCalendar
from ..catalog import CatalogService, ReadMode, SourceSpec, TaskDef
from ..catalog.reader import scope
from ..release import Filled, ReleaseService
from ..runs import FailureKind, PriorAttempt, RunQueue
from ..warehouse import Slice, Warehouse, WarehouseAccount
from .executor import TaskFailure, Work
from .kube import PodPhase, PodStatus, SyncPods
from .spec import SinkAddress, SyncJobSpec
from .transform import StatementRunner

__all__ = ["SyncExecutor", "pick_snapshot"]

logger = logging.getLogger(__name__)

POLL_S = 5.0


def pick_snapshot(have: Mapping[date, date], biz_date: date) -> date | None:
    """过去某一天的快照用哪一份：它自己 → 之后最近的一份 → 之前最近的一份。

    have：手上每一份 → 它其实是哪天的样子。★ 按「其实是哪天」比，不按放在哪天比：借来的那份只是
    复制品，挑中它，等于拿当初借的旧样子接着往前传，原件后来重跑过也传不过来。
    """

    def rank(day: date) -> tuple[bool, int, bool]:
        real = have[day]
        # 同一天的样子有好几份时用原件
        return real < biz_date, abs((real - biz_date).days), day != real

    return min(have, key=rank, default=None)


class SyncExecutor:
    copies = True

    def __init__(
        self,
        *,
        catalog: CatalogService,
        warehouse: Warehouse,
        queue: RunQueue,
        releases: ReleaseService,
        pods: SyncPods,
        calendar: BizCalendar,
        sink: SinkAddress,
        account: Callable[[], Awaitable[WarehouseAccount]],
        closed_tenants: Callable[[], Awaitable[Sequence[UUID]]],
        clock: Callable[[], datetime],
        poll_s: float = POLL_S,
    ) -> None:
        """account：分析库的同步账号。closed_tenants：已关闭企业的名单，它们的行不搬。"""
        self._catalog = catalog
        self._warehouse = warehouse
        self._queue = queue
        self._releases = releases
        self._pods = pods
        self._calendar = calendar
        self._sink = sink
        self._account = account
        self._closed_tenants = closed_tenants
        self._clock = clock
        self._poll = poll_s
        self._runner = StatementRunner(warehouse, poll_s=poll_s)

    # ───────────────────────────── 接手

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None:
        """Pod 有名字、能看到跑到哪，接着等它最省。"""
        name = prior.external_ref
        if name is None:
            return None  # 还没开始搬
        if prior.rows_read is None:
            # 是复制快照的那条语句：停掉重来
            await self._warehouse.kill(work.staging.table.zone, name)
            return None
        if (await self._status(name)).phase is PodPhase.GONE:
            return None  # 名字记了、Pod 还没起
        if not await self._warehouse.exists(work.staging):
            await self._drop(name)
            return None
        source = await self._source(work.task)
        return await self._wait(work, source, name, prior.rows_read, (), self._borrowing(work))

    # ───────────────────────────── 做一天

    async def fill(self, work: Work) -> Filled:
        mode = work.task.read_mode
        if mode is ReadMode.MERGE:
            raise TaskFailure(FailureKind.CONFIG, "还不支持「按更新时间合并」这种读法")
        borrowed = self._borrowing(work)
        if borrowed is not None:
            have = pick_snapshot(
                await self._releases.snapshot_days(work.task.table), work.lease.biz_date
            )
            if have is not None:
                return await self._copy(work, have)
            # 一份都没有：只能读现在的
        source = await self._source(work.task)
        change = await self._catalog.schema_change(work.task, source)
        if change.blocked:
            raise TaskFailure(
                FailureKind.CONFIG,
                f"{source.code} 的 {work.task.export_view} 变了：{change.describe()}",
            )
        before = await self._count(work, source)
        name = f"dp-sync-{work.lease.run_uuid.hex}-a{work.lease.attempt_no}"
        await self._queue.note(work.lease, external_ref=name, rows_read=before)
        if before == 0:
            return self._filled(work, 0, 0, borrowed)  # 真的没有数据，不用起 Pod
        spec = await self._spec(work, source)
        await self._launch(name, spec)
        return await self._wait(work, source, name, before, spec.secrets, borrowed)

    def _borrowing(self, work: Work) -> date | None:
        """快照、而且不是最近一天：业务库里已经查不到那天的样子了，现在读到的算最近一天的。"""
        latest = self._calendar.due(self._clock())
        past = work.lease.biz_date < latest
        return latest if work.task.read_mode is ReadMode.SNAPSHOT and past else None

    async def _source(self, task: TaskDef) -> SourceSpec:
        assert task.source_uuid is not None
        return await self._catalog.source_spec(task.source_uuid)

    async def _count(self, work: Work, source: SourceSpec) -> int:
        start, end = self._calendar.range(work.lease.biz_date)
        assert work.task.export_view is not None
        return await self._catalog.reader.count(
            source,
            work.task.export_view,
            time_column=work.task.time_column,
            start=start,
            end=end,
            closed=await self._closed_tenants(),
        )

    async def _spec(self, work: Work, source: SourceSpec) -> SyncJobSpec:
        task = work.task
        start, end = self._calendar.range(work.lease.biz_date)
        assert task.export_view is not None
        return SyncJobSpec(
            source=source,
            view=task.export_view,
            columns=tuple(c for c in task.table.columns if c.name != task.table.date_column),
            where=scope(task.time_column, start, end, await self._closed_tenants()),
            biz_date=work.lease.biz_date,
            staging=work.staging,
            sink=self._sink,
            account=await self._account(),
        )

    @staticmethod
    def _filled(work: Work, before: int, after: int, borrowed: date | None) -> Filled:
        return Filled(
            source_rows=(before, after),
            append_only=work.task.read_mode is ReadMode.APPEND,
            borrowed_from=borrowed,
        )

    # ───────────────────────────── Pod

    async def _launch(self, name: str, spec: SyncJobSpec) -> None:
        try:
            await self._pods.launch(name, spec)
        except KubeError as exc:
            await self._drop(name)
            raise _kube_failure(exc) from exc

    async def _status(self, name: str) -> PodStatus:
        try:
            return await self._pods.status(name)
        except KubeError as exc:
            raise _kube_failure(exc) from exc

    async def _drop(self, name: str) -> None:
        try:
            await self._pods.remove(name)
        except KubeError as exc:
            logger.warning("同步 Pod %s 没删掉，等定时清理：%s", name, exc)

    async def _wait(
        self,
        work: Work,
        source: SourceSpec,
        name: str,
        before: int,
        secrets: tuple[str, ...],
        borrowed: date | None = None,
    ) -> Filled:
        """★ 停机、租约丢了会从这里取消出去，那时不删 Pod：接手的人要接着等它。"""
        while True:
            status = await self._status(name)
            if status.phase is PodPhase.SUCCEEDED:
                break
            if status.phase is PodPhase.FAILED:
                log = await self._pods.tail(name, (*secrets, source.password))
                await self._drop(name)
                raise TaskFailure(FailureKind.TRANSIENT, f"同步 Pod 失败了：\n{log}")
            if status.phase is PodPhase.GONE:
                raise TaskFailure(FailureKind.TRANSIENT, "同步 Pod 被删掉了")
            rows = await self._warehouse.rows(work.staging.slice)
            try:
                await work.progress.saw(
                    rows,
                    rows_written=rows,
                    waiting_for=f"同步 Pod 写了 {rows} 行（{status.reason or status.phase.value}）",
                )
            except TaskFailure:
                await self._drop(name)
                raise
            await asyncio.sleep(self._poll)
        await self._drop(name)
        return self._filled(work, before, await self._count(work, source), borrowed)

    # ───────────────────────────── 过去的快照

    async def _copy(self, work: Work, have: date) -> Filled:
        table, staging = work.task.table, work.staging
        origin = await self._releases.get(table, have)
        assert origin is not None
        real = origin.borrowed_from or have
        rows = await self._releases.rows_of(table, have)
        label = f"run_{work.lease.tag}"
        await self._runner.run(
            work,
            asyncio.create_task(self._warehouse.copy(Slice(staging.table, have), staging, label)),
            label,
        )
        return Filled(
            source_rows=(rows, rows),
            # 写它其实是哪天的样子；就是这一天的，不算借
            borrowed_from=None if real == work.lease.biz_date else real,
        )


def _kube_failure(exc: KubeError) -> TaskFailure:
    # 没有权限、内容不合规：重试也一样
    kind = FailureKind.CONFIG if exc.status in {400, 401, 403, 422} else FailureKind.TRANSIENT
    return TaskFailure(kind, str(exc))
