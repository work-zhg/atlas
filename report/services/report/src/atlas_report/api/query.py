from __future__ import annotations

from typing import Any, Literal, TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..access import AccessControl
from ..dashboards import SkippedFilter
from ..datasets import Rollup
from ..i18n import t
from ..query import (
    Compare,
    DimRef,
    FailureCode,
    QueryFailure,
    QueryFailureOut,
    QueryResult,
    Scalar,
    StructuredQuery,
    TrialError,
    TrialValue,
)
from .deps import CallerDep, ReportDep, SessionDep

router = APIRouter(prefix="/v1", tags=["取数"])

VALUES_LIMIT = 500


class QueryIn(BaseModel):
    dashboard: UUID | None = None
    chart: UUID | None = None
    query: StructuredQuery | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    variant: Literal["main", "spark"] = "main"
    compare: Compare | None = None
    refresh: bool = False


class TrialIn(BaseModel):
    dataset: UUID
    expr: str = Field(max_length=4000)
    by: str | None = None
    rollup: Rollup | None = None


class ValuesIn(BaseModel):
    dataset: UUID
    field: str
    q: str | None = None


class PreviewIn(BaseModel):
    dataset: UUID


class FailedOut(TypedDict):
    """取不到数：不是报错，说清原因。"""

    ok: Literal[False]
    failure: QueryFailureOut


class ChartFailedOut(FailedOut):
    skipped: list[SkippedFilter]


class ChartDataOut(TypedDict):
    ok: Literal[True]
    result: QueryResult | None
    skipped: list[SkippedFilter]


class ValuesOut(TypedDict):
    ok: Literal[True]
    values: list[Scalar]
    truncated: bool


class PreviewColumn(TypedDict):
    key: str
    label: str


class PreviewOut(TypedDict):
    ok: Literal[True]
    columns: list[PreviewColumn]
    rows: list[list[Scalar]]


@router.post("/query")
async def run_query(
    body: QueryIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> ChartDataOut | ChartFailedOut:
    dashboards = rp.dashboards(session)
    service = rp.query(session)
    now = rp.now()
    skipped: list[SkippedFilter] = []
    try:
        if body.query is None:
            if body.dashboard is None or body.chart is None:
                raise QueryFailure(FailureCode.BAD_QUERY, t("query.empty"))
            bound, defn = await dashboards.bind_saved(
                c, body.dashboard, body.chart, body.filters, now
            )
            view_compare = (bound.view.get("options") or {}).get("compare")
            compare = Compare(view_compare) if view_compare in ("yoy", "pop") else None
        else:
            bound, defn = await dashboards.bind_draft(
                c, body.dashboard, body.query, body.filters, now, chart_uuid=body.chart
            )
            compare = body.compare
        skipped = bound.skipped
        query = bound.query
        if body.variant == "spark":
            if defn is None:
                raise QueryFailure(FailureCode.DATASET_DELETED, t("dataset.deleted"))
            spark = service.spark(query, defn)
            if spark is None:
                return {"ok": True, "result": None, "skipped": skipped}
            query, compare = spark, None
        result = await service.run(
            c,
            query,
            bound.conditions,
            compare=compare if query.dims == [] else None,
            refresh=body.refresh,
        )
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view(), "skipped": skipped}
    return {"ok": True, "result": result, "skipped": skipped}


@router.post("/query/trial")
async def trial(
    body: TrialIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> TrialValue | TrialError | FailedOut:
    AccessControl.require_manager(c)
    try:
        return await rp.query(session).trial(
            c, body.dataset, body.expr, body.by, rollup=body.rollup
        )
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view()}


@router.post("/query/values")
async def values(
    body: ValuesIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> ValuesOut | FailedOut:
    """一个维度的取值，按出现的先后（有排序依据的按依据）。要能看这个数据集。"""
    q = StructuredQuery(dataset=body.dataset, dims=[DimRef(field=body.field)], limit=VALUES_LIMIT)
    try:
        result = await rp.query(session).run(c, q, [])
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view()}
    vals: list[Scalar] = [r[0] for r in result.rows if r and r[0] is not None]
    if body.q:
        vals = [v for v in vals if body.q.strip().lower() in str(v).lower()]
    return {"ok": True, "values": vals, "truncated": result.truncated}


@router.post("/query/preview")
async def preview(
    body: PreviewIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> PreviewOut | FailedOut:
    try:
        cols, rows = await rp.query(session).preview(c, body.dataset)
        defn = await rp.datasets(session).definition(body.dataset)
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view()}
    label = defn.label if defn is not None else str
    return {"ok": True, "columns": [{"key": k, "label": label(k)} for k in cols], "rows": rows}
