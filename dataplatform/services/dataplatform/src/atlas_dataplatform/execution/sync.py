from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from atlas_kube import KubeError

from ..calendar import BizCalendar
from ..catalog import CatalogService, ReadMode, SourceMark, SourceSpec, TaskDef
from ..catalog.reader import scope
from ..i18n import t
from ..release import Filled, Release, ReleaseService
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
    def rank(day: date) -> tuple[bool, int, bool]:
        real = have[day]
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

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None:
        name = prior.external_ref
        if name is None:
            return None
        if prior.rows_read is None:
            await self._warehouse.kill(work.staging.table.zone, name)
            return None
        if (await self._status(name)).phase is PodPhase.GONE:
            return None
        if not await self._warehouse.exists(work.staging):
            await self._drop(name)
            return None
        source = await self._source(work.task)
        before = SourceMark(prior.rows_read)
        return await self._wait(work, source, name, before, (), self._borrowing(work))

    async def fill(self, work: Work) -> Filled:
        mode = work.task.read_mode
        if mode is ReadMode.MERGE:
            raise TaskFailure(FailureKind.CONFIG, t("sync.mergeUnsupported"))
        borrowed = self._borrowing(work)
        if borrowed is not None:
            have = pick_snapshot(
                await self._releases.snapshot_days(work.task.table), work.lease.biz_date
            )
            if have is not None:
                await self._releases.stage(work.staging)
                return await self._copy(work, have)
        source = await self._source(work.task)
        change = await self._catalog.schema_change(work.task, source)
        if change.blocked:
            raise TaskFailure(
                FailureKind.CONFIG,
                t(
                    "sync.schemaChanged",
                    source=source.code,
                    export_view=work.task.export_view,
                    change=change.describe(),
                ),
            )
        before = await self._mark(work, source)
        if work.lease.live and (same := await self._released(work, before)):
            return Filled(
                source_rows=(before.rows, before.rows), source_mark=str(before), kept=same
            )
        await self._releases.stage(work.staging)
        name = f"dp-sync-{work.lease.run_uuid.hex}-a{work.lease.attempt_no}"
        await self._queue.note(work.lease, external_ref=name, rows_read=before.rows)
        if before.rows == 0:
            return self._filled(work, before, before, borrowed)
        spec = await self._spec(work, source)
        await self._launch(name, spec)
        return await self._wait(work, source, name, before, spec.secrets, borrowed)

    def _borrowing(self, work: Work) -> date | None:
        latest = self._calendar.due(self._clock())
        past = work.lease.biz_date < latest
        return latest if work.task.read_mode is ReadMode.SNAPSHOT and past else None

    async def _source(self, task: TaskDef) -> SourceSpec:
        assert task.source_uuid is not None
        return await self._catalog.source_spec(task.source_uuid)

    async def _released(self, work: Work, mark: SourceMark) -> Release | None:
        return await self._releases.same_as_released(
            work.task.table, work.lease.biz_date, str(mark)
        )

    async def _mark(self, work: Work, source: SourceSpec) -> SourceMark:
        start, end = self._calendar.range(work.lease.biz_date)
        assert work.task.export_view is not None
        return await self._catalog.reader.mark(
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
    def _filled(work: Work, before: SourceMark, after: SourceMark, borrowed: date | None) -> Filled:
        return Filled(
            source_rows=(before.rows, after.rows),
            append_only=work.task.read_mode is ReadMode.APPEND,
            borrowed_from=borrowed,
            source_mark=str(after) if after == before else None,
        )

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
        before: SourceMark,
        secrets: tuple[str, ...],
        borrowed: date | None = None,
    ) -> Filled:
        while True:
            status = await self._status(name)
            if status.phase is PodPhase.SUCCEEDED:
                break
            if status.phase is PodPhase.FAILED:
                log = await self._pods.tail(name, (*secrets, source.password))
                await self._drop(name)
                raise TaskFailure(FailureKind.TRANSIENT, t("pod.failed", log=log))
            if status.phase is PodPhase.GONE:
                raise TaskFailure(FailureKind.TRANSIENT, t("pod.deleted"))
            rows = await self._warehouse.rows(work.staging.slice)
            try:
                await work.progress.saw(
                    rows,
                    rows_written=rows,
                    waiting_for=t(
                        "pod.written", rows=rows, reason=status.reason or status.phase.value
                    ),
                )
            except TaskFailure:
                await self._drop(name)
                raise
            await asyncio.sleep(self._poll)
        await self._drop(name)
        return self._filled(work, before, await self._mark(work, source), borrowed)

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
            borrowed_from=None if real == work.lease.biz_date else real,
        )


def _kube_failure(exc: KubeError) -> TaskFailure:
    kind = FailureKind.CONFIG if exc.status in {400, 401, 403, 422} else FailureKind.TRANSIENT
    return TaskFailure(kind, str(exc))
