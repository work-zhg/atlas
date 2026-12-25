"""看板接口。任何成员都能建（草稿）；主人、报表管理员能改删；已发布的企业里人人能打开。

GET    /v1/dashboards                                    我能打开的，分页：已发布的 + 我的草稿
GET    /v1/dashboards/summary                            各分类、各分组有几个
POST   /v1/dashboards                                    新建（草稿）（201）
GET    /v1/dashboards/{d}                                整份：排版、样式、图表、筛选器，
以及用到的数据集定义
PUT    /v1/dashboards/{d}                                看板编辑：整份替换；带 version
DELETE /v1/dashboards/{d}
POST   /v1/dashboards/{d}/charts                         图表编辑器存一张新图；带 version（201）
PUT    /v1/dashboards/{d}/charts/{c}                     改一张图；带 version
DELETE /v1/dashboards/{d}/charts/{c}?version=
POST   /v1/dashboards/{d}/charts/{c}/copy-to             复制到另一个看板（拷一份）；
带目标的 version
POST   /v1/dashboards/{d}/publish                        发布 / 撤回成草稿；带 version
POST   /v1/dashboards/{d}/copy                           复制一份到自己名下（草稿）（201）
PUT    /v1/dashboards/{d}/star                           收藏 / 取消
POST   /v1/dashboards/{d}/export                         导出数据（xlsx，每张图一个工作表），
按当前筛选
GET    /v1/time-presets                                  时间筛选的常用范围
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller
from ..dashboards import (
    DAY_PRESETS,
    MINUTE_PRESETS,
    MONTH_PRESETS,
    ChartDoc,
    DashboardDoc,
    DashboardFilter,
    DashboardView,
    DataExport,
)
from ..wiring import Report
from .deps import CallerDep, ReportDep, SessionDep
from .views import (
    ChartOut,
    DashboardBriefOut,
    DashboardOut,
    chart_view,
    dashboard_detail,
    dashboard_view,
    definition_view,
)

router = APIRouter(prefix="/v1", tags=["看板"])


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    group: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=500)


class DashboardDocIn(DashboardDoc):
    version: int


class ChartIn(ChartDoc):
    version: int


class PublishIn(BaseModel):
    published: bool
    version: int


class CopyIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)


class CopyToIn(BaseModel):
    target: UUID
    version: int


class StarIn(BaseModel):
    on: bool


class ExportIn(BaseModel):
    #: {filter_uuid: 值}：时间是常用范围的 id 或 {from, to}；维度是取值列表
    filters: dict[str, Any] = Field(default_factory=dict)


class TimePreset(TypedDict):
    id: str
    label: str


class TimePresetsOut(TypedDict):
    month: list[TimePreset]
    day: list[TimePreset]
    #: 指标库的：选到分钟
    minute: list[TimePreset]


@router.get("/time-presets")
async def time_presets(_: CallerDep) -> TimePresetsOut:
    return {
        "month": [{"id": k, "label": v} for k, v in MONTH_PRESETS.items()],
        "day": [{"id": k, "label": v} for k, v in DAY_PRESETS.items()],
        "minute": [{"id": k, "label": v} for k, v in MINUTE_PRESETS.items()],
    }


class DashboardsOut(TypedDict):
    items: list[DashboardBriefOut]
    total: int


@router.get("/dashboards")
async def list_dashboards(
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
    view: DashboardView = DashboardView.ALL,
    group: str | None = None,
    q: str = "",
    editable: bool = False,
    sort: Literal["group", "updated"] = "group",
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> DashboardsOut:
    rows, total = await rp.dashboards(session).page(
        c,
        DashboardFilter(view=view, group=group, q=q, editable=editable),
        newest=sort == "updated",
        offset=(page - 1) * size,
        limit=size,
    )
    owners = await rp.access.names(c, [r.dashboard.owner_uid for r in rows])
    return {
        "items": [
            dashboard_view(
                r.dashboard,
                c,
                charts=r.charts,
                starred=r.starred,
                owner_name=owners.get(r.dashboard.owner_uid),
            )
            for r in rows
        ],
        "total": total,
    }


class DashboardGroup(TypedDict):
    name: str
    dashboards: int


class ViewCounts(TypedDict):
    """列表页四个分类各有几个看板（DashboardView）。"""

    all: int
    starred: int
    mine: int
    draft: int


class DashboardSummaryOut(TypedDict):
    counts: ViewCounts
    groups: list[DashboardGroup]


# ★ 写在 /dashboards/{dashboard_uuid} 前面，否则 summary 会被当成看板编号
@router.get("/dashboards/summary")
async def summary(c: CallerDep, rp: ReportDep, session: SessionDep) -> DashboardSummaryOut:
    s = await rp.dashboards(session).summary(c)
    return {
        "counts": {
            "all": s.counts[DashboardView.ALL],
            "starred": s.counts[DashboardView.STARRED],
            "mine": s.counts[DashboardView.MINE],
            "draft": s.counts[DashboardView.DRAFT],
        },
        "groups": [{"name": g, "dashboards": n} for g, n in s.groups],
    }


@router.post("/dashboards", status_code=201)
async def create(
    body: DashboardIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DashboardOut:
    d = await rp.dashboards(session).create(
        c, body.name, group=body.group, description=body.description
    )
    return dashboard_detail(d, c, owner_name=c.name, datasets={})


async def _full(rp: Report, c: Caller, session: AsyncSession, dashboard_uuid: UUID) -> DashboardOut:
    service = rp.dashboards(session)
    d = await service.get(c, dashboard_uuid)
    owners = await rp.access.names(c, [d.owner_uid])
    starred = await service.starred(c, dashboard_uuid)
    defs = await rp.datasets(session).definitions(list({ch.dataset_uuid for ch in d.charts}))
    return dashboard_detail(
        d,
        c,
        starred=starred,
        owner_name=owners.get(d.owner_uid),
        datasets={
            str(u): definition_view(defn, c.readable(defn.ref())) for u, defn in defs.items()
        },
    )


@router.get("/dashboards/{dashboard_uuid}")
async def get_dashboard(
    dashboard_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DashboardOut:
    return await _full(rp, c, session, dashboard_uuid)


@router.put("/dashboards/{dashboard_uuid}")
async def save(
    dashboard_uuid: UUID, body: DashboardDocIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DashboardOut:
    doc = DashboardDoc.model_validate(body.model_dump(exclude={"version"}))
    await rp.dashboards(session).save(c, dashboard_uuid, doc, expected_version=body.version)
    return await _full(rp, c, session, dashboard_uuid)


@router.delete("/dashboards/{dashboard_uuid}", status_code=204)
async def delete(
    dashboard_uuid: UUID, c: CallerDep, rp: ReportDep, session: SessionDep
) -> Response:
    await rp.dashboards(session).delete(c, dashboard_uuid)
    return Response(status_code=204)


class ChartSavedOut(TypedDict):
    chart: ChartOut
    dashboard: DashboardOut


@router.post("/dashboards/{dashboard_uuid}/charts", status_code=201)
async def add_chart(
    dashboard_uuid: UUID, body: ChartIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> ChartSavedOut:
    doc = ChartDoc.model_validate(body.model_dump(exclude={"version", "chart_uuid"}))
    chart = await rp.dashboards(session).put_chart(
        c, dashboard_uuid, doc, expected_version=body.version
    )
    return {"chart": chart_view(chart), "dashboard": await _full(rp, c, session, dashboard_uuid)}


@router.put("/dashboards/{dashboard_uuid}/charts/{chart_uuid}")
async def update_chart(
    dashboard_uuid: UUID,
    chart_uuid: UUID,
    body: ChartIn,
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
) -> ChartSavedOut:
    doc = ChartDoc.model_validate(body.model_dump(exclude={"version"}) | {"chart_uuid": chart_uuid})
    chart = await rp.dashboards(session).put_chart(
        c, dashboard_uuid, doc, expected_version=body.version
    )
    return {"chart": chart_view(chart), "dashboard": await _full(rp, c, session, dashboard_uuid)}


@router.delete("/dashboards/{dashboard_uuid}/charts/{chart_uuid}")
async def remove_chart(
    dashboard_uuid: UUID,
    chart_uuid: UUID,
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
    version: int = Query(),
) -> DashboardOut:
    await rp.dashboards(session).remove_chart(
        c, dashboard_uuid, chart_uuid, expected_version=version
    )
    return await _full(rp, c, session, dashboard_uuid)


class ChartCopiedOut(TypedDict):
    chart: ChartOut
    dashboard_uuid: str


@router.post("/dashboards/{dashboard_uuid}/charts/{chart_uuid}/copy-to", status_code=201)
async def copy_chart_to(
    dashboard_uuid: UUID,
    chart_uuid: UUID,
    body: CopyToIn,
    c: CallerDep,
    rp: ReportDep,
    session: SessionDep,
) -> ChartCopiedOut:
    chart = await rp.dashboards(session).copy_chart_to(
        c, dashboard_uuid, chart_uuid, body.target, expected_version=body.version
    )
    return {"chart": chart_view(chart), "dashboard_uuid": str(body.target)}


@router.post("/dashboards/{dashboard_uuid}/publish")
async def publish(
    dashboard_uuid: UUID, body: PublishIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DashboardOut:
    await rp.dashboards(session).publish(
        c, dashboard_uuid, body.published, expected_version=body.version
    )
    return await _full(rp, c, session, dashboard_uuid)


@router.post("/dashboards/{dashboard_uuid}/copy", status_code=201)
async def copy(
    dashboard_uuid: UUID, body: CopyIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> DashboardOut:
    d = await rp.dashboards(session).copy(c, dashboard_uuid, body.name)
    return await _full(rp, c, session, d.dashboard_uuid)


@router.put("/dashboards/{dashboard_uuid}/star")
async def star(
    dashboard_uuid: UUID, body: StarIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> dict[str, bool]:
    await rp.dashboards(session).star(c, dashboard_uuid, body.on)
    return {"starred": body.on}


@router.post("/dashboards/{dashboard_uuid}/export", response_class=Response)
async def export(
    dashboard_uuid: UUID, body: ExportIn, c: CallerDep, rp: ReportDep, session: SessionDep
) -> Response:
    name, data = await DataExport(rp.dashboards(session), rp.query(session)).workbook(
        c, dashboard_uuid, body.filters, rp.now()
    )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
