"""数据集接口。

谁都能看到「有哪些数据集、每个字段和指标是什么」（方便知道该申请什么），看不到的是数据；
建、改、删只有报表管理员。

    GET    /v1/datasets                                   数据集列表，分页（标出我能不能看数据）
    GET    /v1/datasets/summary                           各分析库上有几个数据集，给列表的筛选用
    POST   /v1/datasets                                   从表建（默认私有，登记到用户中心）（201）
    POST   /v1/datasets/promql                            从指标库的一句 PromQL 建（201）
    GET    /v1/datasets/{ds}                              详情：字段、指标、谁能看、表结构核对结果
    PUT    /v1/datasets/{ds}                              改名称说明、时间字段和粒度、字段设置；
    带 version
    PUT    /v1/datasets/{ds}/visibility                   公开 / 私有；带 version
    POST   /v1/datasets/{ds}/metrics                      新建指标；带 version
    PUT    /v1/datasets/{ds}/metrics/{metric}             改指标；带 version
    DELETE /v1/datasets/{ds}/metrics/{metric}?version=    删指标
    POST   /v1/datasets/{ds}/check                        和分析库核对表结构（管理员打开数据集时）
    GET    /v1/datasets/{ds}/fields/{code}/impact         删字段前看影响面：连带删的指标、
    用到它们的图
    DELETE /v1/datasets/{ds}/fields/{code}?version=       删字段（连同指标）
    POST   /v1/datasets/{ds}/columns/{col}/accept         新出现的列加入数据集；带 version
    POST   /v1/datasets/{ds}/columns/{col}/ignore         忽略新出现的列；带 version
    GET    /v1/datasets/{ds}/usage                        哪些图用到了这个数据集，分页
    DELETE /v1/datasets/{ds}                              删数据集：还有图在用就 409
"""

from __future__ import annotations

from typing import Literal, TypedDict
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller, Visibility
from ..dashboards import ChartUsage, Status
from ..datasets import (
    Dataset,
    DatasetCreate,
    DatasetFilter,
    DatasetPatch,
    DataType,
    FieldKind,
    FieldPatch,
    MetricDraft,
    PromqlCreate,
    Rollup,
    TimeGrain,
)
from ..errors import Conflict
from ..wiring import Report
from .deps import CallerDep, ManagerDep, ReportDep, SessionDep
from .views import DatasetBriefOut, DatasetOut, dataset_brief, dataset_view

router = APIRouter(prefix="/v1", tags=["数据集"])


class DatasetIn(BaseModel):
    conn_uuid: UUID
    table: str = Field(min_length=1, max_length=255)
    name: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    visibility: Visibility = Visibility.PRIVATE
    time_field: str | None = None
    time_grain: TimeGrain | None = None
    metric_columns: list[str] | None = None


class FieldIn(BaseModel):
    code: str
    label: str = Field(max_length=100)
    kind: FieldKind
    hidden: bool = False
    order_by: str | None = None


class DatasetPatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    time_field: str | None = None
    time_grain: TimeGrain | None = None
    fields: list[FieldIn] | None = None
    version: int


class VisibilityIn(BaseModel):
    visibility: Visibility
    version: int


class MetricDef(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    data_type: DataType
    #: 指标库的数据集：一句 PromQL
    expr: str = Field(min_length=1, max_length=4000)
    #: 只有 PromQL 的要填：几条线放到一起时取哪个
    rollup: Rollup | None = None
    description: str | None = Field(default=None, max_length=500)

    def draft(self, metric_uuid: UUID | None = None) -> MetricDraft:
        return MetricDraft(
            self.name, self.data_type, self.expr, self.description, metric_uuid, self.rollup
        )


class MetricIn(MetricDef):
    version: int


class PromqlDatasetIn(BaseModel):
    conn_uuid: UUID
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    visibility: Visibility = Visibility.PRIVATE
    #: 第一个指标；其余的建好以后再加
    metric: MetricDef


class VersionIn(BaseModel):
    version: int


async def _names(
    rp: Report, caller: Caller, session: AsyncSession, datasets: list[Dataset]
) -> tuple[dict[UUID, str], dict[str, str]]:
    conns = await rp.connections(session).names(d.conn_uuid for d in datasets)
    owners = await rp.access.names(caller, [d.created_by for d in datasets])
    return conns, owners


class DatasetsOut(TypedDict):
    items: list[DatasetBriefOut]
    total: int


@router.get("/datasets")
async def list_datasets(
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
    conn: UUID | None = None,
    visibility: Visibility | None = None,
    q: str = "",
    readable: Literal["all", "yes"] = "all",
    sort: Literal["name", "updated"] = "name",
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> DatasetsOut:
    items, total = await rp.datasets(session).page(
        DatasetFilter(
            conn_uuid=conn, visibility=visibility, q=q, readable_by=c if readable == "yes" else None
        ),
        newest=sort == "updated",
        offset=(page - 1) * size,
        limit=size,
    )
    conns, owners = await _names(rp, c, session, items)
    return {
        "items": [
            dataset_brief(
                d, c, conn_name=conns.get(d.conn_uuid), owner_name=owners.get(d.created_by)
            )
            for d in items
        ],
        "total": total,
    }


class ConnectionDatasets(TypedDict):
    conn_uuid: str
    name: str
    datasets: int


class DatasetSummaryOut(TypedDict):
    total: int
    connections: list[ConnectionDatasets]


# ★ 写在 /datasets/{dataset_uuid} 前面，否则 summary 会被当成数据集编号
@router.get("/datasets/summary")
async def summary(_: CallerDep, rp: ReportDep, session: SessionDep) -> DatasetSummaryOut:
    counts = await rp.datasets(session).per_connection()
    names = await rp.connections(session).names(counts)
    connections: list[ConnectionDatasets] = [
        {"conn_uuid": str(k), "name": names.get(k, str(k)), "datasets": n}
        for k, n in counts.items()
    ]
    return {
        "total": sum(counts.values()),
        "connections": sorted(connections, key=lambda x: x["name"]),
    }


@router.post("/datasets", status_code=201)
async def create(
    body: DatasetIn, c: ManagerDep, rp: ReportDep, session: SessionDep, request: Request
) -> DatasetOut:
    ds = await rp.datasets(session).create(
        c,
        DatasetCreate(
            conn_uuid=body.conn_uuid,
            table=body.table,
            name=body.name,
            description=body.description,
            visibility=body.visibility,
            time_field=body.time_field,
            time_grain=body.time_grain,
            metric_columns=body.metric_columns,
        ),
    )
    return await _created(rp, session, request, ds)


@router.post("/datasets/promql", status_code=201)
async def create_from_promql(
    body: PromqlDatasetIn, c: ManagerDep, rp: ReportDep, session: SessionDep, request: Request
) -> DatasetOut:
    ds = await rp.datasets(session).create_from_promql(
        c,
        PromqlCreate(
            conn_uuid=body.conn_uuid,
            name=body.name,
            metric=body.metric.draft(),
            description=body.description,
            visibility=body.visibility,
        ),
    )
    return await _created(rp, session, request, ds)


async def _created(rp: Report, session: AsyncSession, request: Request, ds: Dataset) -> DatasetOut:
    # 建成私有后建的人是所有者：重新取一次授权快照，返回的「能不能看」才对
    c = await rp.access.caller(request.headers)
    conns, owners = await _names(rp, c, session, [ds])
    return dataset_view(
        ds, c, conn_name=conns.get(ds.conn_uuid), owner_name=owners.get(ds.created_by)
    )


async def _detail(rp: Report, c: Caller, session: AsyncSession, dataset_uuid: UUID) -> DatasetOut:
    ds = await rp.datasets(session).get(dataset_uuid)
    conns, owners = await _names(rp, c, session, [ds])
    return dataset_view(
        ds, c, conn_name=conns.get(ds.conn_uuid), owner_name=owners.get(ds.created_by)
    )


@router.get("/datasets/{dataset_uuid}")
async def get_dataset(
    dataset_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DatasetOut:
    return await _detail(rp, c, session, dataset_uuid)


@router.put("/datasets/{dataset_uuid}")
async def update(
    dataset_uuid: UUID, body: DatasetPatchIn, c: ManagerDep, rp: ReportDep, session: SessionDep
) -> DatasetOut:
    await rp.datasets(session).update(
        c,
        dataset_uuid,
        DatasetPatch(
            name=body.name,
            description=body.description,
            time_field=body.time_field,
            time_grain=body.time_grain,
            fields=[FieldPatch(f.code, f.label, f.kind, f.hidden, f.order_by) for f in body.fields]
            if body.fields is not None
            else None,
        ),
        expected_version=body.version,
    )
    return await _detail(rp, c, session, dataset_uuid)


@router.put("/datasets/{dataset_uuid}/visibility")
async def set_visibility(
    dataset_uuid: UUID,
    body: VisibilityIn,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    request: Request,
) -> DatasetOut:
    await rp.datasets(session).set_visibility(
        c, dataset_uuid, body.visibility, expected_version=body.version
    )
    return await _detail(rp, await rp.access.caller(request.headers), session, dataset_uuid)


@router.post("/datasets/{dataset_uuid}/metrics", status_code=201)
async def add_metric(
    dataset_uuid: UUID, body: MetricIn, c: ManagerDep, rp: ReportDep, session: SessionDep
) -> DatasetOut:
    await rp.datasets(session).put_metric(dataset_uuid, body.draft(), expected_version=body.version)
    return await _detail(rp, c, session, dataset_uuid)


@router.put("/datasets/{dataset_uuid}/metrics/{metric_uuid}")
async def update_metric(
    dataset_uuid: UUID,
    metric_uuid: UUID,
    body: MetricIn,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
) -> DatasetOut:
    await rp.datasets(session).put_metric(
        dataset_uuid, body.draft(metric_uuid), expected_version=body.version
    )
    return await _detail(rp, c, session, dataset_uuid)


@router.delete("/datasets/{dataset_uuid}/metrics/{metric_uuid}")
async def remove_metric(
    dataset_uuid: UUID,
    metric_uuid: UUID,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    version: int = Query(),
) -> DatasetOut:
    await rp.datasets(session).remove_metric(dataset_uuid, metric_uuid, expected_version=version)
    return await _detail(rp, c, session, dataset_uuid)


class DatasetCheckedOut(DatasetOut):
    #: 分析库连上了、核对过；False 时给的还是上一次的结果
    checked: bool


@router.post("/datasets/{dataset_uuid}/check")
async def check(
    dataset_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DatasetCheckedOut:
    """管理员打开数据集时核对一次表结构（第二个核对时机）。连不上时结果不变。"""
    result = await rp.datasets(session).check_schema(dataset_uuid, reason="打开数据集")
    detail = await _detail(rp, c, session, dataset_uuid)
    return {**detail, "checked": result is not None}


class ImpactMetric(TypedDict):
    metric_uuid: str
    name: str


class ImpactChart(TypedDict):
    chart_uuid: str
    title: str
    dashboard_uuid: str
    dashboard_name: str
    owner_name: str
    status: Status


class ImpactOut(TypedDict):
    metrics: list[ImpactMetric]
    charts: list[ImpactChart]


@router.get("/datasets/{dataset_uuid}/fields/{code}/impact")
async def impact(
    dataset_uuid: UUID, code: str, c: ManagerDep, rp: ReportDep, session: SessionDep
) -> ImpactOut:
    """删字段前列出影响面：数据集说哪些指标用到了它，看板说哪些图用到了这些指标或这个字段。"""
    datasets = rp.datasets(session)
    ds = await datasets.get(dataset_uuid)
    metrics = datasets.affected_metrics(ds, code)
    usage = await rp.dashboards(session).usage(
        dataset_uuid, metrics=[m.metric_uuid for m in metrics], fields=[code]
    )
    owners = await rp.access.names(c, [u.owner_uid for u in usage])
    return {
        "metrics": [{"metric_uuid": str(m.metric_uuid), "name": m.name} for m in metrics],
        "charts": [
            {
                "chart_uuid": str(u.chart_uuid),
                "title": u.title,
                "dashboard_uuid": str(u.dashboard_uuid),
                "dashboard_name": u.dashboard_name,
                "owner_name": owners.get(u.owner_uid, u.owner_uid),
                "status": Status(u.status),
            }
            for u in usage
        ],
    }


@router.delete("/datasets/{dataset_uuid}/fields/{code}")
async def remove_field(
    dataset_uuid: UUID,
    code: str,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    version: int = Query(),
) -> DatasetOut:
    await rp.datasets(session).remove_field(dataset_uuid, code, expected_version=version)
    return await _detail(rp, c, session, dataset_uuid)


@router.post("/datasets/{dataset_uuid}/columns/{column}/accept")
async def accept_column(
    dataset_uuid: UUID,
    column: str,
    body: VersionIn,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
) -> DatasetOut:
    await rp.datasets(session).accept_column(dataset_uuid, column, expected_version=body.version)
    return await _detail(rp, c, session, dataset_uuid)


@router.post("/datasets/{dataset_uuid}/columns/{column}/ignore")
async def ignore_column(
    dataset_uuid: UUID,
    column: str,
    body: VersionIn,
    c: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
) -> DatasetOut:
    await rp.datasets(session).ignore_column(dataset_uuid, column, expected_version=body.version)
    return await _detail(rp, c, session, dataset_uuid)


class DatasetUsageOut(TypedDict):
    items: list[UsageRow]
    total: int


class UsageRow(TypedDict):
    chart_uuid: str
    title: str
    dashboard_uuid: str | None
    dashboard_name: str
    owner_name: str
    status: Status


@router.get("/datasets/{dataset_uuid}/usage")
async def usage(
    dataset_uuid: UUID,
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> DatasetUsageOut:
    await rp.datasets(session).get(dataset_uuid)
    rows, total = await rp.dashboards(session).usage_page(
        dataset_uuid, offset=(page - 1) * size, limit=size
    )
    owners = await rp.access.names(c, [u.owner_uid for u in rows])

    def view(u: ChartUsage) -> UsageRow:
        # 别人的草稿只露出「有一张图在用」，不露出看板名字
        seen = u.status == Status.PUBLISHED.value or u.owner_uid == c.operator_uid
        return {
            "chart_uuid": str(u.chart_uuid),
            "title": u.title if seen else "（草稿里的图）",
            "dashboard_uuid": str(u.dashboard_uuid) if seen else None,
            "dashboard_name": u.dashboard_name if seen else "别人的草稿",
            "owner_name": owners.get(u.owner_uid, u.owner_uid),
            "status": Status(u.status),
        }

    return {"items": [view(u) for u in rows], "total": total}


@router.delete("/datasets/{dataset_uuid}", status_code=204)
async def delete(dataset_uuid: UUID, c: ManagerDep, rp: ReportDep, session: SessionDep) -> Response:
    used = await rp.dashboards(session).charts_on(dataset_uuid)
    if used:
        raise Conflict(
            "DATASET_IN_USE", f"还有 {used} 张图在用这个数据集，先删掉或换掉这些图", charts=used
        )
    await rp.datasets(session).delete(c, dataset_uuid)
    return Response(status_code=204)
