from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date, datetime, timedelta
from uuid import UUID

from atlas_base import joined, uuid7
from atlas_dataviews import Every
from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import (
    CatalogService,
    ReadMode,
    SourceError,
    TableInfo,
    TaskDef,
    TaskGraph,
)
from ..catalog.names import title_of
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..release import ReleaseService
from ..runs import NewRun, RunQueue
from .model import (
    Backfill,
    BackfillPlan,
    BackfillStatus,
    Batch,
    BatchKind,
    BatchStatus,
)
from .repository import BatchRepository

__all__ = ["ScheduleService"]

logger = logging.getLogger(__name__)

MAX_BACKFILL_DAYS = 400
LIVE_KEPT = timedelta(days=3)
LIVE_DROPS_AT_ONCE = 200

ClosedTenants = Callable[[], Awaitable[Sequence[UUID]]]


class ScheduleService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        calendar: BizCalendar,
        catalog: CatalogService,
        queue: RunQueue,
        releases: ReleaseService,
        alerts: Alerts,
        closed_tenants: ClosedTenants,
        live_every_s: Callable[[], int],
    ) -> None:
        self._sessions = sessions
        self._calendar = calendar
        self._catalog = catalog
        self._queue = queue
        self._releases = releases
        self._alerts = alerts
        self._closed_tenants = closed_tenants
        self._live_every_s = live_every_s
        self._not_yet = ""

    async def open_daily(self, now: datetime) -> date | None:
        due = self._calendar.due(now)
        async with self._sessions() as s:
            last = await BatchRepository(s).last_daily()
        biz_date = due if last is None else date.fromordinal(last.toordinal() + 1)
        if biz_date > due:
            return None
        await self._refresh_sources(biz_date)
        graph = await self._catalog.graph()
        if not len(graph):
            self._log_not_yet("暂无任务")
            return None
        absent = sorted({t for task in graph.tasks.values() for t in task.absent})
        if last is None and absent:
            self._log_not_yet(f"以下数据表暂无来源：{', '.join(absent)}")
            return None
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            batch_uuid = await repo.insert(biz_date, BatchKind.DAILY, now=now)
            if batch_uuid is None:
                return None
            await self._queue.cancel(s, await repo.running(BatchKind.LIVE, biz_date))
            await self._create_runs(
                s, batch_uuid, biz_date, BatchKind.DAILY, graph, graph.tasks.values(), now
            )
        logger.info("开了 %s 的批次，%s 个任务", biz_date, len(graph))
        return biz_date

    async def open_live(self, now: datetime) -> list[date]:
        every = timedelta(seconds=self._live_every_s())
        if not every:
            return []
        dates = self._calendar.live_dates(now)
        async with self._sessions() as s:
            rounds = await BatchRepository(s).live_rounds(dates)
        ready = [
            d
            for d in dates
            if d not in rounds
            or (not rounds[d].running and now - rounds[d].last_opened_at >= every)
        ]
        if not ready:
            return []
        graph = await self._catalog.graph()
        tasks = graph.live()
        absent = sorted({t for task in tasks for t in task.absent})
        if absent:
            self._log_not_yet(f"白天的一轮用到的数据表暂无来源：{', '.join(absent)}")
        if absent or not tasks:
            return []
        # 逐个：平时一天，凌晨那批开出来之前是两天；每天各自一个事务
        return [d for d in ready if await self._open_round(d, now, graph, tasks)]

    async def _open_round(
        self, biz_date: date, now: datetime, graph: TaskGraph, tasks: Sequence[TaskDef]
    ) -> bool:
        async with self._sessions() as s, s.begin():
            batch_uuid = await BatchRepository(s).insert(biz_date, BatchKind.LIVE, now=now)
            if batch_uuid is None:
                return False
            await self._create_runs(s, batch_uuid, biz_date, BatchKind.LIVE, graph, tasks, now)
        return True

    async def clean_live(self, now: datetime) -> int:
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            old = await repo.old_live(now - LIVE_KEPT, LIVE_DROPS_AT_ONCE)
            if old:
                runs = await self._queue.forget(s, old)
                await self._releases.forget_results(s, runs)
                await repo.drop(old)
        return len(old)

    async def _refresh_sources(self, biz_date: date) -> None:
        notes = await self._catalog.refresh_sources()
        # 逐个：清单里真有变化才有，平时是空的
        for n in notes:
            where = t("note.view", source=n.source, view=n.view) if n.view else n.source
            await self._alerts.add(
                AlertKind.SOURCE,
                t("note.at", where=where, message=n.message),
                dedupe_key=f"{biz_date}:{n.source}:{n.view}:{n.message}",
                biz_date=biz_date,
            )

    def _log_not_yet(self, reason: str) -> None:
        if reason != self._not_yet:
            self._not_yet = reason
            logger.warning("不开批次：%s（业务库登记了吗？）", reason)

    async def _create_runs(
        self,
        session: AsyncSession,
        batch_uuid: UUID,
        biz_date: date,
        kind: BatchKind,
        graph: TaskGraph,
        tasks: Iterable[TaskDef],
        now: datetime | None = None,
    ) -> None:
        picked = {t.task_uuid: t for t in tasks}
        await self._queue.create(
            session,
            batch_uuid=batch_uuid,
            biz_date=biz_date,
            priority=kind.priority,
            live=kind is BatchKind.LIVE,
            now=now,
            runs=[
                NewRun(
                    task_uuid=task.task_uuid,
                    source_uuid=task.source_uuid,
                    waits_for=graph.upstreams(task.task_uuid) & picked.keys(),
                    broken=t("run.noProducer", absent=list(task.absent)) if task.absent else None,
                )
                for task in picked.values()
            ],
        )

    async def advance(self) -> int:
        released = await self._queue.release_ready()
        await self._settle()
        await self._open_backfills()
        return released

    async def _settle(self) -> None:
        async with self._sessions() as s:
            running = await BatchRepository(s).in_status(BatchStatus.RUNNING)
            standing = await self._queue.standing(s, [b.batch_uuid for b in running])
        over = [b for b in running if standing[b.batch_uuid].settled]
        # 逐个：这一轮刚跑完的批次，通常一个；每个各自一个事务
        for batch in over:
            await self._settle_one(batch.batch_uuid)

    async def _settle_one(self, batch_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            batch = await BatchRepository(s).get(batch_uuid, lock=True)
            if batch is None or batch.status != BatchStatus.RUNNING.value:
                return
            st = (await self._queue.standing(s, [batch_uuid]))[batch_uuid]
            if not st.settled:
                return
            batch.settle(total=st.total, succeeded=st.succeeded, failed=st.failed)
            if st.failed and batch.kind != BatchKind.LIVE.value:
                await self._alert_stuck(s, batch)

    async def _alert_stuck(self, session: AsyncSession, batch: Batch) -> None:
        failed = await self._queue.failed(session, batch.batch_uuid)
        codes = {t.task_uuid: t.code for t in (await self._catalog.graph()).tasks.values()}
        why = joined(
            t(
                "note.at",
                where=codes.get(r.task_uuid) or t("task.offline"),
                message=r.problem or "",
            )
            for r in failed
        )
        await self._alerts.add_in(
            session,
            AlertKind.STUCK,
            t("alert.stuck", biz_date=batch.biz_date, count=len(failed), why=why),
            dedupe_key=f"{batch.batch_uuid}:{sum(r.attempt_no for r in failed)}",
            biz_date=batch.biz_date,
            batch_uuid=batch.batch_uuid,
        )

    async def _open_backfills(self) -> None:
        async with self._sessions() as s:
            repo = BatchRepository(s)
            running = await repo.running_backfills()
            if not running:
                return
            busy = await repo.unfinished_backfills([b.backfill_uuid for b in running])
        ready = [b for b in running if b.backfill_uuid not in busy]
        if not ready:
            return
        opening = [b.next_date for b in ready if b.next_date is not None]
        if opening:
            await self._refresh_sources(min(opening))
        graph = await self._catalog.graph()
        # 逐个：正在补的几次，每次各自往前走一天
        for b in ready:
            await self._next_day(b.backfill_uuid, graph)

    async def _next_day(self, backfill_uuid: UUID, graph: TaskGraph) -> None:
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            backfill = await repo.backfill(backfill_uuid, lock=True)
            if backfill is None or backfill.status != BackfillStatus.RUNNING.value:
                return
            batches = await repo.batches_of(backfill_uuid)
            if any(b.status != BatchStatus.DONE.value for b in batches):
                return
            if backfill.next_date is None:
                backfill.status = BackfillStatus.DONE.value
                return
            chosen = (await repo.backfill_tasks([backfill_uuid]))[backfill_uuid]
            tasks = [graph.tasks[t] for t in chosen if t in graph.tasks]
            if not tasks:
                backfill.status = BackfillStatus.CANCELLED.value
                return
            batch_uuid = await repo.insert(
                backfill.next_date, BatchKind.BACKFILL, backfill_uuid=backfill_uuid
            )
            assert batch_uuid is not None, "backfill 行锁着，同一天不会开两次"
            await self._create_runs(
                s, batch_uuid, backfill.next_date, BatchKind.BACKFILL, graph, tasks
            )
            await repo.step(backfill)

    async def recount(self) -> list[date]:
        async with self._sessions() as s:
            batches = await BatchRepository(s).to_recount()
        if not batches:
            return []
        graph = await self._catalog.graph()
        closed = await self._closed_tenants()
        again = []
        # 逐个：平时只有昨天一个
        for batch in batches:
            try:
                changed = await self._changed(batch, graph, closed)
            except SourceError as exc:
                logger.info("%s 再对账先跳过：%s", batch.biz_date, exc)
                continue
            if await self._rerun_changed(batch, changed):
                again.append(batch.biz_date)
        return again

    async def _changed(
        self, batch: Batch, graph: TaskGraph, closed: Sequence[UUID]
    ) -> dict[UUID, str]:
        start, end = self._calendar.range(batch.biz_date)
        out: dict[UUID, str] = {}
        # 逐个：按天追加的同步任务，现在只有一个；一个业务库同时只读一路
        for task in graph.tasks.values():
            if task.read_mode is not ReadMode.APPEND or task.source_uuid is None:
                continue
            assert task.export_view is not None
            source = await self._catalog.source_spec(task.source_uuid)
            want = await self._catalog.reader.count(
                source,
                task.export_view,
                time_column=task.time_column,
                start=start,
                end=end,
                closed=closed,
            )
            got = await self._releases.rows_of(task.table, batch.biz_date)
            if want > got:
                out[task.task_uuid] = t(
                    "recount.changed", title=title_of(task.table), got=got, want=want
                )
        return out

    async def _rerun_changed(self, batch: Batch, changed: dict[UUID, str]) -> bool:
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            if not await repo.recounted(batch.batch_uuid) or not changed:
                return False
            runs = await self._queue.find(s, batch.batch_uuid, changed)
            # 逐个：变了的同步任务，现在最多一个
            for run_uuid in runs:
                await self._queue.reset(s, run_uuid, with_downstream=True)
            await repo.reopen(batch.batch_uuid)
            await self._alerts.add_in(
                s,
                AlertKind.RECOUNT,
                t(
                    "alert.recount",
                    biz_date=batch.biz_date,
                    changes=joined(changed.values()),
                ),
                dedupe_key=str(batch.batch_uuid),
                biz_date=batch.biz_date,
                batch_uuid=batch.batch_uuid,
            )
        return True

    async def topic_tables(self) -> dict[str, list[TableInfo]]:
        graph = await self._catalog.graph()
        topics = {t.topic_uuid: t.code for t in await self._catalog.topic_rows()}
        out: dict[str, list[TableInfo]] = {}
        for task in graph.tasks.values():
            if task.topic_uuid is not None:
                out.setdefault(topics[task.topic_uuid], []).append(task.table)
        return out

    async def freshness_groups(self) -> list[list[TableInfo]]:
        groups: dict[tuple[str, Every], list[TableInfo]] = {}
        for topic, tables in (await self.topic_tables()).items():
            for table in tables:
                groups.setdefault((topic, table.every), []).append(table)
        return [*groups.values()]

    async def backfill(
        self, plan: BackfillPlan, *, now: datetime, operator: str
    ) -> tuple[Backfill, set[UUID]]:
        if plan.date_from > plan.date_to:
            raise Invalid("DATE_RANGE", t("backfill.dateOrder"))
        if plan.date_to > self._calendar.due(now):
            raise Invalid("DATE_RANGE", t("backfill.tooRecent", due=self._calendar.due(now)))
        if (plan.date_to - plan.date_from).days >= MAX_BACKFILL_DAYS:
            raise Invalid("DATE_RANGE", t("backfill.tooLong", count=MAX_BACKFILL_DAYS))
        graph = await self._catalog.graph()
        by_code = {t.code: t for t in graph.tasks.values()}
        unknown = [c for c in plan.tasks if c not in by_code]
        if unknown or not plan.tasks:
            raise Invalid(
                "TASK_UNKNOWN",
                t("backfill.unknownTasks", unknown=list(unknown))
                if unknown
                else t("backfill.selectTasks"),
            )
        picked = {by_code[c].task_uuid for c in plan.tasks}
        if plan.with_downstream:
            picked |= graph.downstreams(picked)
        await self._assert_upstreams_released(graph, picked, plan)
        backfill = Backfill(
            backfill_uuid=uuid7(),
            date_from=plan.date_from,
            date_to=plan.date_to,
            next_date=plan.date_from,
            with_downstream=plan.with_downstream,
            reason=plan.reason,
            operator=operator,
            status=BackfillStatus.RUNNING.value,
        )
        async with self._sessions() as s, s.begin():
            await BatchRepository(s).add_backfill(backfill, picked)
        return backfill, picked

    async def _assert_upstreams_released(
        self, graph: TaskGraph, picked: set[UUID], plan: BackfillPlan
    ) -> None:
        outside = {up for t in picked for up in graph.upstreams(t)} - picked
        missing = await self._releases.unreleased(
            [graph.tasks[u].table for u in outside], plan.date_from, plan.date_to
        )
        if missing:
            days: dict[str, list[date]] = {}
            names: dict[str, str] = {}
            for table, day in missing:
                days.setdefault(table.code, []).append(day)
                names[table.code] = title_of(table)
            detail = joined(
                t("backfill.missingDays", table=names[c], first=min(d), count=len(d))
                for c, d in days.items()
            )
            raise Invalid(
                "UPSTREAM_MISSING", t("backfill.upstreamMissing", detail=detail), tables=[*days]
            )

    async def cancel(self, backfill_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            backfill = await repo.backfill(backfill_uuid, lock=True)
            if backfill is None:
                raise NotFound("BACKFILL_NOT_FOUND", t("backfill.missing"))
            if backfill.status != BackfillStatus.RUNNING.value:
                raise Conflict("BACKFILL_OVER", t("backfill.over"))
            backfill.status = BackfillStatus.CANCELLED.value
            batches = [
                b.batch_uuid
                for b in await repo.batches_of(backfill_uuid)
                if b.status != BatchStatus.DONE.value
            ]
            await self._queue.cancel(s, batches)
            await repo.resettle(batches)

    async def rerun(self, run_uuid: UUID, *, with_downstream: bool) -> None:
        run, _ = await self._queue.get(run_uuid)
        if run.live:
            raise Conflict("RUN_LIVE", t("run.live"))
        await self._refresh_sources(run.biz_date)
        async with self._sessions() as s, s.begin():
            batch_uuid = await self._queue.reset(s, run_uuid, with_downstream=with_downstream)
            await BatchRepository(s).reopen(batch_uuid)

    async def batches(self, *kinds: BatchKind, offset: int, limit: int) -> tuple[list[Batch], int]:
        async with self._sessions() as s:
            return await BatchRepository(s).page(kinds, offset=offset, limit=limit)

    async def batch(self, batch_uuid: UUID) -> Batch:
        async with self._sessions() as s:
            batch = await BatchRepository(s).get(batch_uuid)
        if batch is None:
            raise NotFound("BATCH_NOT_FOUND", t("batch.missing"))
        return batch

    async def backfills(
        self, *, offset: int, limit: int
    ) -> tuple[list[tuple[Backfill, list[UUID]]], int]:
        async with self._sessions() as s:
            repo = BatchRepository(s)
            rows, total = await repo.backfills(offset=offset, limit=limit)
            tasks = await repo.backfill_tasks([b.backfill_uuid for b in rows])
        return [(b, tasks.get(b.backfill_uuid, [])) for b in rows], total
