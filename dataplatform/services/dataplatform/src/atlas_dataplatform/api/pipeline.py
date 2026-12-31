from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from typing import Annotated, Any, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_dataviews import Every, ViewKind
from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints

from ..alerts import AlertKind
from ..catalog import Layer, SourceStatus, TaskGraph
from ..catalog.names import about, title_of, topic_title
from ..i18n import t
from ..release import CheckLevel
from ..runs import FailureKind, Outcome, RunAttempt, RunStatus, TaskRun
from ..schedule import Backfill, BackfillPlan, BackfillStatus, Batch, BatchKind, BatchStatus
from ..wiring import DataPlatform

__all__ = ["PipelineRoutes"]

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


class RerunIn(BaseModel):
    with_downstream: bool = True


class BackfillIn(BaseModel):
    tasks: Annotated[list[str], Field(min_length=1, max_length=200)]
    date_from: date
    date_to: date
    with_downstream: bool = True
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TopicOut(TypedDict):
    """一个主题：它的表定稿该到哪天、到了没有；当天的数更新到几点。

    live_until 是当天的数截至什么时候，没有当天更新的表就是 null；live_behind 是停了太久。
    """

    code: str
    title: str
    deadline: str
    biz_date: date | None
    released_at: str | None
    behind: bool
    late: bool
    live_until: str | None
    live_behind: bool


class OverviewOut(TypedDict):
    due: date
    timezone: str
    topics: list[TopicOut]
    latest: BatchOut | None


class BatchesOut(TypedDict):
    data: list[BatchOut]
    total: int


class BatchOut(TypedDict):
    batch_uuid: UUID
    biz_date: date
    kind: BatchKind
    backfill_uuid: UUID | None
    status: BatchStatus
    opened_at: str
    finished_at: str | None
    total: int
    succeeded: int
    failed: int


class RunOut(TypedDict):
    run_uuid: UUID
    batch_uuid: UUID
    task: str | None
    title: str
    layer: Layer | None
    biz_date: date
    status: RunStatus
    attempt_no: int
    retry_at: str | None
    started_at: str | None
    finished_at: str | None
    progress_at: str | None
    failure_kind: FailureKind | None
    error: str | None


class BatchRunOut(RunOut):
    """批次里的一条运行；waits_for：还在等哪几条。"""

    waits_for: list[UUID]


class PipelineBatchOut(BatchOut):
    runs: list[BatchRunOut]


class PipelineRunCheck(TypedDict):
    attempt_no: int
    code: str
    level: CheckLevel
    passed: bool
    message: str


class PipelineRunOut(RunOut):
    attempts: list[AttemptOut]
    checks: list[PipelineRunCheck]


class AttemptOut(TypedDict):
    attempt_no: int
    worker: str
    outcome: Outcome | None
    started_at: str
    finished_at: str | None
    rows_read: int | None
    rows_written: int | None
    borrowed_from: date | None
    error: str | None


class TableRow(TypedDict):
    code: str
    title: str
    description: str
    layer: Layer
    view: ViewKind | None
    every: Every
    latest: date | None
    upstreams: list[str]


class TablesOut(TypedDict):
    data: list[TableRow]
    total: int


class SourceRow(TypedDict):
    source_uuid: UUID
    code: str
    status: SourceStatus
    reason: str | None
    checked_at: str | None


class SourcesOut(TypedDict):
    data: list[SourceRow]
    total: int


class AlertRow(TypedDict):
    alert_uuid: UUID
    kind: AlertKind
    message: str
    biz_date: date | None
    batch_uuid: UUID | None
    created_at: str


class AlertsOut(TypedDict):
    data: list[AlertRow]
    total: int


class BackfillsOut(TypedDict):
    data: list[BackfillOut]
    total: int


class BackfillOut(TypedDict):
    backfill_uuid: UUID
    tasks: list[str]
    date_from: date
    date_to: date
    next_date: date | None
    with_downstream: bool
    reason: str
    operator: str
    status: BackfillStatus
    created_at: str


class PipelineRoutes:
    def __init__(self, platform: DataPlatform, operator: Callable[..., Any]) -> None:
        self._dp = platform
        self.router = APIRouter(prefix="/pipeline", dependencies=[Depends(operator)])
        add = self.router.add_api_route
        add("/overview", self.overview, methods=["GET"])
        add("/batches", self.batches, methods=["GET"])
        add("/batches/{batch_uuid}", self.batch, methods=["GET"])
        add("/runs/{run_uuid}", self.run, methods=["GET"])
        add("/runs/{run_uuid}/rerun", self.rerun, methods=["POST"], status_code=204)
        add("/tables", self.tables, methods=["GET"])
        add("/sources", self.sources, methods=["GET"])
        add("/alerts", self.alerts, methods=["GET"])
        add("/backfills", self.backfills, methods=["GET"])
        add("/backfills/{backfill_uuid}/cancel", self.cancel, methods=["POST"], status_code=204)

        async def create(body: BackfillIn, stamp: OperatorStamp = Depends(operator)) -> BackfillOut:
            return await self._create_backfill(body, stamp)

        add("/backfills", create, methods=["POST"], status_code=201)

    async def overview(self) -> OverviewOut:
        """每个主题定稿到哪天、几点发布的、该不该着急，当天的数截至几点；最近一个每日批次。"""
        dp = self._dp
        now = dp.clock()
        due = dp.calendar.due(now)
        tables = await dp.schedule.topic_tables()
        batches, _ = await dp.schedule.batches(BatchKind.DAILY, offset=0, limit=1)
        deadlines = await dp.deadlines.of(due)
        live = await dp.deadlines.live(now, tables)
        topics: list[TopicOut] = []
        # 逐个：主题只有几个
        for topic in await dp.catalog.topic_rows():
            released = await dp.freshness.latest(tables.get(topic.code, []), settled=True)
            behind = released.biz_date is None or released.biz_date < due
            deadline = deadlines.get(topic.code)
            today = live.get(topic.code)
            topics.append(
                {
                    "code": topic.code,
                    "title": topic_title(topic.code, topic.title),
                    "deadline": f"{topic.deadline:%H:%M}",
                    "biz_date": released.biz_date,
                    "released_at": iso(released.released_at),
                    "behind": behind,
                    "late": behind and deadline is not None and now >= deadline,
                    "live_until": iso(today.data_until) if today else None,
                    "live_behind": today is not None and today.behind is not None,
                }
            )
        return {
            "due": due,
            "timezone": dp.settings.timezone,
            "topics": topics,
            "latest": (await self._batches_out(batches))[0] if batches else None,
        }

    async def batches(
        self, kind: BatchKind | None = None, limit: Limit = 20, offset: Offset = 0
    ) -> BatchesOut:
        """不写 kind 就只列每日同步和补数：当天更新的几分钟一批，混在一起会把它们冲走。"""
        kinds = [kind] if kind else [BatchKind.DAILY, BatchKind.BACKFILL]
        rows, total = await self._dp.schedule.batches(*kinds, offset=offset, limit=limit)
        return {"data": await self._batches_out(rows), "total": total}

    async def _batches_out(self, rows: list[Batch]) -> list[BatchOut]:
        async with self._dp.sessions() as s:
            standing = await self._dp.queue.standing(s, [b.batch_uuid for b in rows])
        return [
            {
                "batch_uuid": b.batch_uuid,
                "biz_date": b.biz_date,
                "kind": BatchKind(b.kind),
                "backfill_uuid": b.backfill_uuid,
                "status": BatchStatus(b.status),
                "opened_at": b.opened_at.isoformat(),
                "finished_at": iso(b.finished_at),
                "total": standing[b.batch_uuid].total,
                "succeeded": standing[b.batch_uuid].succeeded,
                "failed": standing[b.batch_uuid].failed,
            }
            for b in rows
        ]

    async def batch(self, batch_uuid: UUID) -> PipelineBatchOut:
        dp = self._dp
        layers = list(Layer)
        batch = await dp.schedule.batch(batch_uuid)
        graph = await dp.catalog.graph()
        runs = (await dp.queue.of_batches([batch_uuid])).get(batch_uuid, [])
        waits = await dp.queue.waits_for([r.run_uuid for r in runs])
        order = {uid: (layers.index(t.table.layer), t.code) for uid, t in graph.tasks.items()}
        runs = sorted(runs, key=lambda r: order.get(r.task_uuid, (len(layers), "")))
        (out,) = await self._batches_out([batch])
        return {
            **out,
            "runs": [
                {**self._run_out(r, graph), "waits_for": waits.get(r.run_uuid, [])} for r in runs
            ],
        }

    @staticmethod
    def _run_out(run: TaskRun, graph: TaskGraph) -> RunOut:
        task = graph.tasks.get(run.task_uuid)
        return {
            "run_uuid": run.run_uuid,
            "batch_uuid": run.batch_uuid,
            "task": task.code if task else None,
            "title": title_of(task.table) if task else t("task.offline"),
            "layer": task.table.layer if task else None,
            "biz_date": run.biz_date,
            "status": RunStatus(run.status),
            "attempt_no": run.attempt_no,
            "retry_at": iso(run.not_before) if run.status == RunStatus.QUEUED.value else None,
            "started_at": iso(run.started_at),
            "finished_at": iso(run.finished_at),
            "progress_at": iso(run.progress_at),
            "failure_kind": FailureKind(run.failure_kind) if run.failure_kind else None,
            "error": run.problem,
        }

    async def run(self, run_uuid: UUID) -> PipelineRunOut:
        dp = self._dp
        run, attempts = await dp.queue.get(run_uuid)
        checks = await dp.releases.results(run_uuid)
        return {
            **self._run_out(run, await dp.catalog.graph()),
            "attempts": [self._attempt_out(a) for a in attempts],
            "checks": [
                {
                    "attempt_no": c.attempt_no,
                    "code": c.code,
                    "level": CheckLevel(c.level),
                    "passed": c.passed,
                    "message": c.finding,
                }
                for c in checks
            ],
        }

    @staticmethod
    def _attempt_out(a: RunAttempt) -> AttemptOut:
        return {
            "attempt_no": a.attempt_no,
            "worker": a.worker,
            "outcome": Outcome(a.outcome) if a.outcome else None,
            "started_at": a.created_at.isoformat(),
            "finished_at": iso(a.finished_at),
            "rows_read": a.rows_read,
            "rows_written": a.rows_written,
            "borrowed_from": a.borrowed_from,
            "error": a.problem,
        }

    async def tables(self) -> TablesOut:
        """有任务产出的全部表：几十张，补数据时要从里面选，一次给全。"""
        graph = await self._dp.catalog.graph()
        tasks = sorted(graph.tasks.values(), key=lambda t: t.code)
        live = {t.task_uuid for t in graph.live()}
        views = self._dp.views.views
        dates = await self._dp.releases.latest_dates([t.table for t in tasks])
        return {
            "data": [
                {
                    "code": t.code,
                    "title": title_of(t.table),
                    "description": about(t.table),
                    "layer": t.table.layer,
                    "view": views[t.code].kind if t.code in views else None,
                    "every": Every.MINUTES if t.task_uuid in live else Every.DAY,
                    "latest": dates.get(t.table.table_uuid),
                    "upstreams": sorted(graph.tasks[u].code for u in t.upstreams),
                }
                for t in tasks
            ],
            "total": len(tasks),
        }

    async def sources(self) -> SourcesOut:
        """业务库：平台自己的几个系统。★ 不给地址和账号。"""
        rows = await self._dp.catalog.sources()
        return {
            "data": [
                {
                    "source_uuid": r.source_uuid,
                    "code": r.code,
                    "status": SourceStatus(r.status),
                    "reason": r.problem,
                    "checked_at": iso(r.checked_at),
                }
                for r in rows
            ],
            "total": len(rows),
        }

    async def alerts(self, limit: Limit = 20, offset: Offset = 0) -> AlertsOut:
        rows, total = await self._dp.alerts.list(offset=offset, limit=limit)
        return {
            "data": [
                {
                    "alert_uuid": a.alert_uuid,
                    "kind": AlertKind(a.kind),
                    "message": a.words,
                    "biz_date": a.biz_date,
                    "batch_uuid": a.batch_uuid,
                    "created_at": a.created_at.isoformat(),
                }
                for a in rows
            ],
            "total": total,
        }

    async def backfills(self, limit: Limit = 20, offset: Offset = 0) -> BackfillsOut:
        rows, total = await self._dp.schedule.backfills(offset=offset, limit=limit)
        graph = await self._dp.catalog.graph()
        return {"data": [self._backfill_out(b, t, graph) for b, t in rows], "total": total}

    @staticmethod
    def _backfill_out(b: Backfill, tasks: Iterable[UUID], graph: TaskGraph) -> BackfillOut:
        return {
            "backfill_uuid": b.backfill_uuid,
            "tasks": sorted(graph.tasks[t].code for t in tasks if t in graph.tasks),
            "date_from": b.date_from,
            "date_to": b.date_to,
            "next_date": b.next_date,
            "with_downstream": b.with_downstream,
            "reason": b.reason,
            "operator": OperatorStamp.shown(b.operator),
            "status": BackfillStatus(b.status),
            "created_at": b.created_at.isoformat(),
        }

    async def rerun(self, run_uuid: UUID, body: RerunIn) -> None:
        await self._dp.schedule.rerun(run_uuid, with_downstream=body.with_downstream)

    async def _create_backfill(self, body: BackfillIn, stamp: OperatorStamp) -> BackfillOut:
        backfill, tasks = await self._dp.schedule.backfill(
            BackfillPlan(
                tasks=tuple(body.tasks),
                date_from=body.date_from,
                date_to=body.date_to,
                with_downstream=body.with_downstream,
                reason=body.reason,
            ),
            now=self._dp.clock(),
            operator=stamp.who,
        )
        return self._backfill_out(backfill, tasks, await self._dp.catalog.graph())

    async def cancel(self, backfill_uuid: UUID) -> None:
        await self._dp.schedule.cancel(backfill_uuid)
