"""/ops/v1/pipeline：运营中心「数据平台」模块用的运维接口。

看   现在的情况 · 批次 · 一次运行（尝试、检查结果） · 有哪些表 · 业务库 · 告警 · 补数据
做   重跑一条 · 补数据 · 停掉补数据

★ 只有运行情况，没有业务数据：行数、耗时、报错；表里的内容一行都不给。
★ 列表统一 {data, total}，参数 limit、offset（和运营中心别的列表一样）。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Annotated, Any, TypedDict
from uuid import UUID

from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints

from ..catalog import Layer, TaskGraph
from ..runs import RunAttempt, TaskRun
from ..schedule import Backfill, BackfillPlan, Batch, BatchKind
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


def _at(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class TopicOut(TypedDict):
    """一个主题：它的表今天该出到哪天、出了没有。"""

    code: str
    title: str
    deadline: str
    biz_date: date | None
    released_at: str | None
    behind: bool
    late: bool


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
    kind: str
    backfill_uuid: UUID | None
    status: str
    opened_at: str | None
    finished_at: str | None
    total: int
    succeeded: int
    failed: int


class PipelineBatchOut(BatchOut):
    runs: list[dict[str, object]]


class RunOut(TypedDict):
    run_uuid: UUID
    batch_uuid: UUID
    task: str | None
    title: str
    layer: str | None
    biz_date: date
    status: str
    attempt_no: int
    retry_at: str | None
    started_at: str | None
    finished_at: str | None
    progress_at: str | None
    failure_kind: str | None
    error: str | None


class PipelineRunCheck(TypedDict):
    attempt_no: int
    code: str
    level: str
    passed: bool
    message: str


class PipelineRunOut(RunOut):
    attempts: list[AttemptOut]
    checks: list[PipelineRunCheck]


class AttemptOut(TypedDict):
    attempt_no: int
    worker: str
    outcome: str | None
    started_at: str | None
    finished_at: str | None
    rows_read: int | None
    rows_written: int | None
    borrowed_from: date | None
    error: str | None


class TableRow(TypedDict):
    code: str
    title: str
    description: str
    layer: str
    published: bool
    latest: date | None
    upstreams: list[str]


class TablesOut(TypedDict):
    data: list[TableRow]
    total: int


class SourceRow(TypedDict):
    source_uuid: UUID
    code: str
    status: str
    reason: str | None
    checked_at: str | None


class SourcesOut(TypedDict):
    data: list[SourceRow]
    total: int


class AlertRow(TypedDict):
    alert_uuid: UUID
    kind: str
    message: str
    biz_date: date | None
    batch_uuid: UUID | None
    created_at: str | None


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
    status: str
    created_at: str | None


class PipelineRoutes:
    def __init__(self, platform: DataPlatform, operator: Callable[..., Any]) -> None:
        """operator：验签名的依赖，给出是哪个运营人员。"""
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

    # ───────────────────────────── 看

    async def overview(self) -> OverviewOut:
        """每个主题的数据到哪天、几点发布的、该不该着急；最近一个每日批次。"""
        dp = self._dp
        now = dp.clock()
        due = dp.calendar.due(now)
        tables = await dp.schedule.topic_tables()
        batches, _ = await dp.schedule.batches(kind=BatchKind.DAILY, offset=0, limit=1)
        deadlines = await dp.deadlines.of(due)
        topics: list[TopicOut] = []
        # 逐个：主题只有几个
        for topic in await dp.catalog.topic_rows():
            released = await dp.freshness.latest(tables.get(topic.code, []))
            behind = released.biz_date is None or released.biz_date < due
            deadline = deadlines.get(topic.code)
            topics.append(
                {
                    "code": topic.code,
                    "title": topic.title,
                    "deadline": f"{topic.deadline:%H:%M}",
                    "biz_date": released.biz_date,
                    "released_at": _at(released.released_at),
                    "behind": behind,
                    "late": behind and deadline is not None and now >= deadline,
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
        rows, total = await self._dp.schedule.batches(kind=kind, offset=offset, limit=limit)
        return {"data": await self._batches_out(rows), "total": total}

    async def _batches_out(self, rows: list[Batch]) -> list[BatchOut]:
        async with self._dp.sessions() as s:
            standing = await self._dp.queue.standing(s, [b.batch_uuid for b in rows])
        return [
            {
                "batch_uuid": b.batch_uuid,
                "biz_date": b.biz_date,
                "kind": b.kind,
                "backfill_uuid": b.backfill_uuid,
                "status": b.status,
                "opened_at": _at(b.created_at),
                "finished_at": _at(b.finished_at),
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
        # 按数据流过的先后排：原始 → 维度 → 明细 → 汇总；撤掉的任务放最后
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
            "title": task.table.title if task else "已撤掉的任务",
            "layer": task.table.layer.value if task else None,
            "biz_date": run.biz_date,
            "status": run.status,
            "attempt_no": run.attempt_no,
            "retry_at": _at(run.not_before) if run.failure_kind and not run.finished_at else None,
            "started_at": _at(run.started_at),
            "finished_at": _at(run.finished_at),
            "progress_at": _at(run.progress_at),
            "failure_kind": run.failure_kind,
            "error": run.error,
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
                    "level": c.level,
                    "passed": c.passed,
                    "message": c.message,
                }
                for c in checks
            ],
        }

    @staticmethod
    def _attempt_out(a: RunAttempt) -> AttemptOut:
        return {
            "attempt_no": a.attempt_no,
            "worker": a.worker,
            "outcome": a.outcome,
            "started_at": _at(a.created_at),
            "finished_at": _at(a.finished_at),
            "rows_read": a.rows_read,
            "rows_written": a.rows_written,
            "borrowed_from": a.borrowed_from,
            "error": a.error,
        }

    async def tables(self) -> TablesOut:
        """有任务产出的全部表：几十张，补数据时要从里面选，一次给全。"""
        graph = await self._dp.catalog.graph()
        tasks = sorted(graph.tasks.values(), key=lambda t: t.code)
        dates = await self._dp.releases.latest_dates([t.table for t in tasks])
        return {
            "data": [
                {
                    "code": t.code,
                    "title": t.table.title,
                    "description": t.table.description,
                    "layer": t.table.layer.value,
                    "published": t.table.published,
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
                    "status": r.status,
                    "reason": r.status_reason,
                    "checked_at": _at(r.checked_at),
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
                    "kind": a.kind,
                    "message": a.message,
                    "biz_date": a.biz_date,
                    "batch_uuid": a.batch_uuid,
                    "created_at": _at(a.created_at),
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
            "operator": b.operator,
            "status": b.status,
            "created_at": _at(b.created_at),
        }

    # ───────────────────────────── 做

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
