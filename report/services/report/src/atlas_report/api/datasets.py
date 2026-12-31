from __future__ import annotations

from typing import Literal, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_dataviews import Cell, ColumnType, cell_of
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller, Visibility
from ..datasets import (
    Dataset,
    DatasetDraft,
    DatasetFilter,
    DataType,
    FieldKind,
    Locked,
    MetricDraft,
    Origin,
    Rollup,
    fields_of,
    kind_of,
)
from ..query import QueryFailure
from ..sources import Column
from ..wiring import Report
from .deps import CallerDep, ManagerDep, ReportDep, SessionDep
from .query import FailedOut
from .views import DatasetBriefOut, DatasetOut, dataset_brief, dataset_view

router = APIRouter(prefix="/v1", tags=["数据集"])

LABELS_MAX = 300


class MetricIn(BaseModel):
    metric_uuid: UUID | None = None
    name: str = Field(default="", max_length=100)
    expr: str = Field(default="", max_length=4000)
    unit: str = Field(default="", max_length=20)
    rollup: Rollup | None = None

    def draft(self) -> MetricDraft:
        return MetricDraft(self.name, self.expr, self.unit, self.rollup, self.metric_uuid)


class SourceIn(BaseModel):
    """数据从哪来、怎么查。query 是一条 SQL；PromQL 的查询写在指标上，这里只用来试跑一条。"""

    origin: Origin
    conn_uuid: UUID | None = None
    query: str = ""


class ColumnIn(BaseModel):
    name: str = Field(max_length=128)
    type: ColumnType


class MeasureIn(SourceIn):
    columns: list[ColumnIn] = Field(default_factory=list, max_length=LABELS_MAX)
    metrics: list[MetricIn]


class LabelIn(BaseModel):
    code: str = Field(max_length=128)
    label: str = Field(default="", max_length=100)


class DatasetIn(SourceIn):
    name: str = Field(max_length=100)
    visibility: Visibility = Visibility.PRIVATE
    fields: list[LabelIn] = Field(default_factory=list, max_length=LABELS_MAX)
    metrics: list[MetricIn]

    def draft(self) -> DatasetDraft:
        return DatasetDraft(
            name=self.name,
            visibility=self.visibility,
            origin=self.origin,
            metrics=[m.draft() for m in self.metrics],
            conn_uuid=self.conn_uuid,
            query=self.query,
            labels={f.code: f.label for f in self.fields},
        )


class DatasetPatchIn(DatasetIn):
    version: int


class DatasetColumn(TypedDict):
    name: str
    title: str
    type: ColumnType
    unit: str


class RanOut(TypedDict):
    """最多 100 行，more 是还有。

    sent 是实际执行的 SQL，data_until 是数据截至时间，只有数据视图的有。
    """

    columns: list[DatasetColumn]
    rows: list[list[Cell]]
    more: bool
    ms: int
    sent: str | None
    data_until: str | None


class MeasuredOut(TypedDict):
    """一个指标现在的值，算不出来时 error 是原因。

    objects 是 PromQL 查到几个对象，只有一个时 value 才有数。
    """

    value: Cell
    objects: int | None
    data_type: DataType | None
    error: str | None
    pos: int


class CurrentOut(TypedDict):
    object: str
    metric: str
    value: Cell
    unit: str
    data_type: DataType


class DatasetRowsOut(TypedDict):
    """最多 100 行。SQL 数据集看 columns 和 rows，PromQL 数据集看 current。"""

    ok: Literal[True]
    columns: list[DatasetColumn]
    rows: list[list[Cell]]
    current: list[CurrentOut]
    more: bool


class DatasetsOut(TypedDict):
    items: list[DatasetBriefOut]
    total: int


_DB_TYPES = {
    ColumnType.TEXT: "text",
    ColumnType.NUMBER: "number",
    ColumnType.DATE: "date",
    ColumnType.TIME: "datetime",
}


def _column(c: Column) -> DatasetColumn:
    kind = kind_of(c.db_type)
    if kind is FieldKind.NUMBER:
        given = ColumnType.NUMBER
    elif kind is FieldKind.TIME:
        whole_day = c.db_type.lower() in ("date", "datev2")
        given = ColumnType.DATE if whole_day else ColumnType.TIME
    else:
        given = ColumnType.TEXT
    return {"name": c.name, "title": c.title, "type": given, "unit": c.unit}


async def _seen(
    rp: Report, c: Caller, session: AsyncSession, datasets: list[Dataset]
) -> dict[UUID, tuple[list[str], str, Locked | None]]:
    own = {
        d.dataset_uuid: d.conn_uuid
        for d in datasets
        if d.origin == Origin.OWN.value and d.conn_uuid is not None
    }
    conns = await rp.connections(session).names([*own.values()])
    titles = await rp.rights.titles() if any(d.views for d in datasets) else {}
    people = await rp.access.names(c, [d.created_by for d in datasets])
    locked = await rp.datasets(session).rule.locked(c, datasets)
    out = {}
    for d in datasets:
        conn = own.get(d.dataset_uuid)
        named = [conns[conn]] if conn in conns else [titles.get(v, v) for v in d.views]
        out[d.dataset_uuid] = (
            named,
            people.get(d.created_by, d.created_by),
            locked.get(d.dataset_uuid),
        )
    return out


@router.get("/datasets")
async def list_datasets(
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
    origin: Origin | None = None,
    visibility: Visibility | None = None,
    q: str = "",
    readable: Literal["all", "yes"] = "all",
    sort: Literal["name", "updated"] = "name",
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> DatasetsOut:
    items, total = await rp.datasets(session).page(
        DatasetFilter(
            origin=origin, visibility=visibility, q=q, readable_by=c if readable == "yes" else None
        ),
        newest=sort == "updated",
        offset=(page - 1) * size,
        limit=size,
    )
    seen = await _seen(rp, c, session, items)
    return {"items": [dataset_brief(d, c, *seen[d.dataset_uuid]) for d in items], "total": total}


@router.post("/datasets/run")
async def run(body: SourceIn, c: ManagerDep, rp: ReportDep, session: SessionDep) -> RanOut:
    """试跑一条查询，不保存。写数据视图的，要有用到的每张视图的数据权限。"""
    datasets = rp.datasets(session)
    place = await datasets.place(c, body.origin, body.conn_uuid)
    found = await datasets.run(c, place, body.query)
    columns = [_column(x) for x in found.columns]
    return {
        "columns": columns,
        "rows": [
            [cell_of(v, x["type"]) for v, x in zip(r, columns, strict=True)] for r in found.rows
        ],
        "more": found.more,
        "ms": found.ms,
        "sent": found.sent or None,
        "data_until": iso(rp.moments.aware(found.until)) if found.until else None,
    }


@router.post("/datasets/measure")
async def measure(
    body: MeasureIn, c: ManagerDep, rp: ReportDep, session: SessionDep
) -> list[MeasuredOut]:
    """算一下这几个指标现在的值，不保存。columns 是刚才试跑出来的列。"""
    datasets = rp.datasets(session)
    place = await datasets.place(c, body.origin, body.conn_uuid)
    fields = fields_of([Column(x.name, _DB_TYPES[x.type]) for x in body.columns], {})
    drafts = [m.draft() for m in body.metrics]
    found = await datasets.measure(c, place, body.query, fields, drafts)
    return [
        {
            "value": None if m.value is None else cell_of(m.value, ColumnType.NUMBER),
            "objects": m.objects,
            "data_type": m.data_type(given.unit, fields) if m.expr is not None else None,
            "error": m.error or None,
            "pos": m.pos,
        }
        for given, m in zip(drafts, found, strict=True)
    ]


async def _detail(rp: Report, c: Caller, session: AsyncSession, ds: Dataset) -> DatasetOut:
    seen = await _seen(rp, c, session, [ds])
    charts = await rp.dashboards(session).charts_on(ds.dataset_uuid)
    return dataset_view(ds, c, *seen[ds.dataset_uuid], charts=charts)


@router.post("/datasets", status_code=201)
async def create(
    body: DatasetIn, c: ManagerDep, rp: ReportDep, session: SessionDep, request: Request
) -> DatasetOut:
    ds = await rp.datasets(session).create(c, body.draft())
    return await _detail(rp, await rp.access.caller(request.headers), session, ds)


@router.get("/datasets/{dataset_uuid}")
async def get_dataset(
    dataset_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DatasetOut:
    """看不了的返回 403，details.ask 是找谁授权。"""
    ds = await rp.datasets(session).get(dataset_uuid)
    await rp.access.can_read(c, ds.ref())
    return await _detail(rp, c, session, ds)


@router.put("/datasets/{dataset_uuid}")
async def replace(
    dataset_uuid: UUID,
    body: DatasetPatchIn,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    request: Request,
) -> DatasetOut:
    """整个保存。不能换数据来源；改了可见范围，原来的授权跟着变。"""
    ds = await rp.datasets(session).replace(
        c, dataset_uuid, body.draft(), expected_version=body.version
    )
    return await _detail(rp, await rp.access.caller(request.headers), session, ds)


@router.delete("/datasets/{dataset_uuid}", status_code=204)
async def delete(dataset_uuid: UUID, c: ManagerDep, rp: ReportDep, session: SessionDep) -> Response:
    """正在用它的图表不会一起删，会显示「数据集已删除」。"""
    await rp.datasets(session).delete(c, dataset_uuid)
    return Response(status_code=204)


@router.get("/datasets/{dataset_uuid}/rows")
async def rows(
    dataset_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DatasetRowsOut | FailedOut:
    try:
        found = await rp.query(session).rows(c, dataset_uuid)
    except QueryFailure as exc:
        return {"ok": False, "failure": exc.view()}
    columns = [_column(x) for x in found.columns]
    return {
        "ok": True,
        "columns": columns,
        "rows": [
            [cell_of(v, x["type"]) for v, x in zip(r, columns, strict=True)] for r in found.rows
        ],
        "current": [
            {
                "object": x.object,
                "metric": x.metric,
                "value": x.value,
                "unit": x.unit,
                "data_type": x.data_type,
            }
            for x in found.current
        ],
        "more": found.more,
    }
