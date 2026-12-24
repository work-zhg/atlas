"""取数接口。看板上每张图各发一次，浏览器并行；取不到数回 200 和原因，看板其他部分照常。

    POST /v1/query          取一张图的数
        看板上已保存的图     {dashboard, chart, filters}
        编辑器里没保存的图   {query, dashboard?, chart?, filters, compare?}
        variant              main（默认）/ spark（指标卡的迷你趋势：第一个指标按时间）
        refresh              跳过缓存重新查（看板上的「刷新」）
        → {ok: true, result, skipped} 或 {ok: false, failure, skipped}
    POST /v1/query/trial    指标试算（报表管理员）：{dataset, expr, by?}
    POST /v1/query/values   一个维度的取值（筛选器的可选项）：{dataset, field, q?}
    POST /v1/query/preview  数据集预览：前 50 行明细（不聚合）：{dataset}

★ 同一套权限、口径、上限：编辑器预览、看板、导出、第二期智能体都走 QueryService.run。
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..access import AccessControl
from ..connections import Busy, DbError
from ..dashboards import SkippedFilter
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
    jsonable,
)
from .deps import CallerDep, ReportDep, SessionDep

router = APIRouter(prefix="/v1", tags=["取数"])

#: 筛选器可选项最多列多少个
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
    expr: str = Field(max_length=2000)
    by: str | None = None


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
    #: 迷你趋势画不出来时为空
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
    today = rp.today()
    skipped: list[SkippedFilter] = []
    try:
        if body.query is None:
            if body.dashboard is None or body.chart is None:
                raise QueryFailure(FailureCode.BAD_QUERY, "要给看板和图，或者一份取数定义")
            bound, defn = await dashboards.bind_saved(
                c, body.dashboard, body.chart, body.filters, today
            )
            view_compare = (bound.view.get("options") or {}).get("compare")
            compare = Compare(view_compare) if view_compare in ("yoy", "pop") else None
        else:
            bound, defn = await dashboards.bind_draft(
                c, body.dashboard, body.query, body.filters, today, chart_uuid=body.chart
            )
            compare = body.compare
        skipped = bound.skipped
        query = bound.query
        if body.variant == "spark":
            if defn is None:
                raise QueryFailure(FailureCode.DATASET_DELETED, "用到的数据集已被删除")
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
    AccessControl.require_manager(c, what="指标试算")
    try:
        return await rp.query(session).trial(c, body.dataset, body.expr, body.by)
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
    """数据集预览：前 50 行（不聚合），隐藏的字段也列出来（预览本来就要能看数据）。"""
    service = rp.query(session)
    try:
        defn = await service.definition(c, body.dataset)
        conn = await service.connection(defn)
        dialect = rp.runner.dialect(conn.kind)
        w = dialect.writer()
        cols = [code for code in defn.fields if code not in defn.missing]
        if not cols:
            raise QueryFailure(FailureCode.FIELD_CHANGED, "字段都在分析库里找不到了")
        order = f" ORDER BY {w.quote(defn.time_field)} DESC" if defn.time_field in cols else ""
        sql = (
            f"SELECT {', '.join(w.quote(cc) for cc in cols)} "
            f"FROM {dialect.table_ref(conn.spec(), defn.table)}{order} LIMIT 50"
        )
        system = await rp.params.load()
        rows = await rp.runner.run(conn, sql, w.params, system=system)
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view()}
    except Busy:
        return {
            "ok": False,
            "failure": {"code": FailureCode.BUSY, "message": "排队中，稍后再试", "details": {}},
        }
    except DbError as exc:
        return {
            "ok": False,
            "failure": {"code": FailureCode.UNREACHABLE, "message": exc.message, "details": {}},
        }
    return {
        "ok": True,
        "columns": [{"key": cc, "label": defn.label(cc)} for cc in cols],
        "rows": [[jsonable(v) for v in r] for r in rows.rows],
    }
