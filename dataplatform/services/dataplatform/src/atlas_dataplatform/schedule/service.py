"""ScheduleService：调度的唯一入口（c4-model/dataplatform/code-schedule.html）。

    open_daily   该开的每日批次开了没有；停机错过几天，从最早错过的那天挨个补开
    advance      上游齐了的放行；批次跑完了、停住了；补数据该开下一天了
    recount      隔天再对一次账：前一天的数据后来又多了，连下游重跑
    overdue      到点了还没发布
    backfill · rerun · cancel   运维接口用

★ 每一步都能重复做，几个副本同时做也没关系：靠唯一约束和「改成功的那个算数」。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import CatalogService, ReadMode, SourceError, TableInfo, TaskGraph, TaskInfo
from ..db.session import Sessions
from ..db.types import utcnow, uuid7
from ..errors import Conflict, Invalid, NotFound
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

#: 一次补数据最多几天：挨个跑，太长的分几次提
MAX_BACKFILL_DAYS = 400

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
    ) -> None:
        """closed_tenants：已关闭企业的名单，对账时两边都不算。"""
        self._sessions = sessions
        self._calendar = calendar
        self._catalog = catalog
        self._queue = queue
        self._releases = releases
        self._alerts = alerts
        self._closed_tenants = closed_tenants
        self._not_yet = ""  # 上次为什么没开第一批

    # ───────────────────────────── 每日批次

    async def open_daily(self, now: datetime) -> date | None:
        """返回这次开了哪一天；没有该开的返回 None。"""
        due = self._calendar.due(now)
        async with self._sessions() as s:
            last = await BatchRepository(s).last_daily()
        # 第一次启动只开最近一天，更早的用补数据
        biz_date = due if last is None else date.fromordinal(last.toordinal() + 1)
        if biz_date > due:
            return None
        await self._refresh_sources(biz_date)
        graph = await self._catalog.graph()
        if not len(graph):
            self._log_not_yet("目录里还没有任务")
            return None
        absent = sorted({t for task in graph.tasks.values() for t in task.absent})
        if last is None and absent:
            # ★ 刚装好、业务库还没登记全：这时开出来的第一批缺着同步任务，一定停住，登记好了那天也
            #   补不回来。只管第一批：以后某张表没了，只停用到它的任务，别的照跑
            self._log_not_yet(f"还没有业务库交出这些表：{', '.join(absent)}")
            return None
        async with self._sessions() as s, s.begin():
            batch_uuid = await BatchRepository(s).insert(biz_date, BatchKind.DAILY, now=now)
            if batch_uuid is None:
                return None  # 别的副本开好了
            await self._create_runs(
                s, batch_uuid, biz_date, BatchKind.DAILY, graph, graph.tasks.values()
            )
        logger.info("开了 %s 的批次，%s 个任务", biz_date, len(graph))
        return biz_date

    async def _refresh_sources(self, biz_date: date) -> None:
        """开批次、重跑之前都重新读一遍业务库的导出清单：业务库发版加了列，这边马上跟上。"""
        notes = await self._catalog.refresh_sources()
        # 逐个：清单里真有变化才有，平时是空的
        for n in notes:
            where = f"{n.source} 的 {n.view}" if n.view else n.source
            await self._alerts.add(
                AlertKind.SOURCE,
                f"{where}：{n.message}",
                dedupe_key=f"{biz_date}:{n.source}:{n.view}:{n.message}",
                biz_date=biz_date,
            )

    def _log_not_yet(self, reason: str) -> None:
        """每 5 秒看一次，原因变了才打日志。"""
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
        tasks: Iterable[TaskInfo],
    ) -> None:
        """把任务图抄下来：这一批按现在的样子跑完，之后发版改了上下游也不影响它。"""
        picked = {t.task_uuid: t for t in tasks}
        await self._queue.create(
            session,
            batch_uuid=batch_uuid,
            biz_date=biz_date,
            priority=kind.priority,
            runs=[
                NewRun(
                    task_uuid=t.task_uuid,
                    source_uuid=t.source_uuid,
                    # 补数据时没选的上游不在这一批里：提交时已经查过它那天发布过
                    waits_for=graph.upstreams(t.task_uuid) & picked.keys(),
                    broken=f"用到的表没有任务产出：{', '.join(t.absent)}" if t.absent else None,
                )
                for t in picked.values()
            ],
        )

    # ───────────────────────────── 推进

    async def advance(self) -> int:
        """返回放行了几条。"""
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
                return  # 别的副本结算过了
            # ★ 锁住批次之后再看一眼：有人可能刚点了重跑（重跑也要改这一行）
            st = (await self._queue.standing(s, [batch_uuid]))[batch_uuid]
            if not st.settled:
                return
            if st.succeeded == st.total:
                batch.status = BatchStatus.DONE.value
            else:
                batch.status = (BatchStatus.STUCK if st.failed else BatchStatus.CANCELLED).value
            batch.finished_at = utcnow()
            if st.failed:
                await self._alert_stuck(s, batch)

    async def _alert_stuck(self, session: AsyncSession, batch: Batch) -> None:
        failed = await self._queue.failed(session, batch.batch_uuid)
        codes = {t.task_uuid: t.code for t in (await self._catalog.graph()).tasks.values()}
        why = "；".join(f"{codes.get(r.task_uuid, '已撤掉的任务')}：{r.error}" for r in failed)
        await self._alerts.add_in(
            session,
            AlertKind.STUCK,
            f"{batch.biz_date} 的批次停住了，{len(failed)} 个任务失败。{why}",
            # 重跑之后又停住是另一件事：尝试次数变了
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
            return  # 上一天还在跑或者停住了
        opening = [b.next_date for b in ready if b.next_date is not None]
        if opening:
            await self._refresh_sources(min(opening))
        graph = await self._catalog.graph()
        # 逐个：正在补的几次，每次各自往前走一天
        for b in ready:
            await self._next_day(b.backfill_uuid, graph)

    async def _next_day(self, backfill_uuid: UUID, graph: TaskGraph) -> None:
        """上一天的批次成功了，才开下一天的；停住了就等人处理。"""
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
                backfill.status = BackfillStatus.CANCELLED.value  # 任务都撤掉了
                return
            batch_uuid = await repo.insert(
                backfill.next_date, BatchKind.BACKFILL, backfill_uuid=backfill_uuid
            )
            assert batch_uuid is not None, "backfill 行锁着，同一天不会开两次"
            await self._create_runs(
                s, batch_uuid, backfill.next_date, BatchKind.BACKFILL, graph, tasks
            )
            await repo.step(backfill)

    # ───────────────────────────── 隔天再对一次账

    async def recount(self) -> list[date]:
        """跨零点很久才写进业务库的行，会落在已经同步完的那一天里。第二天再数一遍，多了就连下游重跑。
        返回重跑了哪几天。"""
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
                continue  # 业务库连不上：下一轮再对
            if await self._rerun_changed(batch, changed):
                again.append(batch.biz_date)
        return again

    async def _changed(
        self, batch: Batch, graph: TaskGraph, closed: Sequence[UUID]
    ) -> dict[UUID, str]:
        start, end = self._calendar.range(batch.biz_date)
        out: dict[UUID, str] = {}
        # 逐个：按天追加的同步任务，现在只有一个；一个业务库同时只读一路
        for t in graph.tasks.values():
            if t.read_mode is not ReadMode.APPEND or t.source_uuid is None:
                continue
            assert t.export_view is not None
            source = await self._catalog.source_spec(t.source_uuid)
            want = await self._catalog.reader.count(
                source,
                t.export_view,
                time_column=t.time_column,
                start=start,
                end=end,
                closed=closed,
            )
            got = await self._releases.rows_of(t.table, batch.biz_date)
            # ★ 只看变多：变少是业务库清了旧数据，不能跟着清
            if want > got:
                out[t.task_uuid] = f"{t.table.title}从 {got} 行变成 {want} 行"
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
                f"{batch.biz_date} 发布之后又有数据写进来，已经重跑："
                + "；".join(changed.values()),
                dedupe_key=str(batch.batch_uuid),
                biz_date=batch.biz_date,
                batch_uuid=batch.batch_uuid,
            )
        return True

    # ───────────────────────────── 最晚完成时间

    async def topic_tables(self) -> dict[str, list[TableInfo]]:
        """主题编码 → 它的几张表。"""
        graph = await self._catalog.graph()
        topics = {t.topic_uuid: t.code for t in await self._catalog.topic_rows()}
        out: dict[str, list[TableInfo]] = {}
        for task in graph.tasks.values():
            if task.topic_uuid is not None:
                out.setdefault(topics[task.topic_uuid], []).append(task.table)
        return out

    async def deadlines(self, biz_date: date) -> dict[str, datetime]:
        """每个主题这一天最晚几点要发布。刚装好、第一批过了点才开的，不催。"""
        async with self._sessions() as s:
            first = await BatchRepository(s).first_daily()
        if first is None:
            return {}
        return {
            t.code: at
            for t in await self._catalog.topic_rows()
            if (at := self._calendar.deadline(biz_date, t.deadline)) > first.created_at
        }

    async def overdue(self, now: datetime) -> list[str]:
        """到了最晚完成时间还没发布的主题；每个主题每天只告警一次。"""
        biz_date = self._calendar.due(now)
        deadlines = await self.deadlines(biz_date)
        tables = await self.topic_tables()
        late = []
        # 逐个：主题只有几个
        for topic in await self._catalog.topic_rows():
            mine = tables.get(topic.code)
            if not mine or topic.code not in deadlines or now < deadlines[topic.code]:
                continue
            missing = await self._releases.unreleased(mine, biz_date, biz_date)
            if not missing:
                continue
            late.append(topic.code)
            await self._alerts.add(
                AlertKind.LATE,
                f"「{topic.title}」{biz_date} 的数据过了 {topic.deadline:%H:%M} 还没发布，"
                f"还差：{', '.join(t.title for t, _ in missing)}",
                dedupe_key=f"{topic.code}:{biz_date}",
                biz_date=biz_date,
            )
        return late

    # ───────────────────────────── 运维接口

    async def backfill(
        self, plan: BackfillPlan, *, now: datetime, operator: str
    ) -> tuple[Backfill, set[UUID]]:
        """补数据：给过去的日期开批次，一天一个、挨个跑，优先级排在每天的批次后面。

        返回这次补数据和它最后要跑哪些任务（连下游）。
        """
        if plan.date_from > plan.date_to:
            raise Invalid("DATE_RANGE", "开始日期不能晚于结束日期")
        if plan.date_to > self._calendar.due(now):
            raise Invalid("DATE_RANGE", f"最晚只能补到 {self._calendar.due(now)}")
        if (plan.date_to - plan.date_from).days >= MAX_BACKFILL_DAYS:
            raise Invalid("DATE_RANGE", f"一次最多补 {MAX_BACKFILL_DAYS} 天，分几次提交")
        graph = await self._catalog.graph()
        by_code = {t.code: t for t in graph.tasks.values()}
        unknown = [c for c in plan.tasks if c not in by_code]
        if unknown or not plan.tasks:
            raise Invalid("TASK_UNKNOWN", f"没有这些任务：{', '.join(unknown) or '（一个都没选）'}")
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
        """没选的上游，那几天必须发布过：没有的话这边会拿空表去算，发布出去全是 0。"""
        outside = {up for t in picked for up in graph.upstreams(t)} - picked
        missing = await self._releases.unreleased(
            [graph.tasks[u].table for u in outside], plan.date_from, plan.date_to
        )
        if missing:
            days: dict[str, list[date]] = {}
            for table, day in missing:
                days.setdefault(table.code, []).append(day)
            detail = "；".join(f"{c}（{d[0]} 起 {len(d)} 天）" for c, d in days.items())
            raise Invalid(
                "UPSTREAM_MISSING", f"上游这几天还没有数据，要一起选上：{detail}", tables=[*days]
            )

    async def cancel(self, backfill_uuid: UUID) -> None:
        """还没跑的都取消；正在跑的让它跑完。"""
        async with self._sessions() as s, s.begin():
            repo = BatchRepository(s)
            backfill = await repo.backfill(backfill_uuid, lock=True)
            if backfill is None:
                raise NotFound("BACKFILL_NOT_FOUND", "这次补数据不存在")
            if backfill.status != BackfillStatus.RUNNING.value:
                raise Conflict("BACKFILL_OVER", "这次补数据已经结束了")
            backfill.status = BackfillStatus.CANCELLED.value
            batches = [
                b.batch_uuid
                for b in await repo.batches_of(backfill_uuid)
                if b.status != BatchStatus.DONE.value
            ]
            await self._queue.cancel(s, batches)
            # 停住的也重新结算一遍：剩下的都取消了
            # 逐个：挨个跑，没完的最多一个
            for batch_uuid in batches:
                await repo.reopen(batch_uuid)

    async def rerun(self, run_uuid: UUID, *, with_downstream: bool) -> None:
        run, _ = await self._queue.get(run_uuid)
        await self._refresh_sources(run.biz_date)
        async with self._sessions() as s, s.begin():
            batch_uuid = await self._queue.reset(s, run_uuid, with_downstream=with_downstream)
            await BatchRepository(s).reopen(batch_uuid)

    async def batches(
        self, *, kind: BatchKind | None, offset: int, limit: int
    ) -> tuple[list[Batch], int]:
        async with self._sessions() as s:
            return await BatchRepository(s).page(kind=kind, offset=offset, limit=limit)

    async def batch(self, batch_uuid: UUID) -> Batch:
        async with self._sessions() as s:
            batch = await BatchRepository(s).get(batch_uuid)
        if batch is None:
            raise NotFound("BATCH_NOT_FOUND", "这个批次不存在")
        return batch

    async def backfills(
        self, *, offset: int, limit: int
    ) -> tuple[list[tuple[Backfill, list[UUID]]], int]:
        async with self._sessions() as s:
            repo = BatchRepository(s)
            rows, total = await repo.backfills(offset=offset, limit=limit)
            tasks = await repo.backfill_tasks([b.backfill_uuid for b in rows])
        return [(b, tasks.get(b.backfill_uuid, [])) for b in rows], total
