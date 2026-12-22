"""DashboardService：看板的唯一入口（c4-model/report/code-dashboards.html）。

    建、改、删    任何成员都能建（草稿）；主人、报表管理员能改删
    存图          编辑器保存一张图；只能用自己能看的数据集；存结构化定义，不存 SQL
    发布、复制    发布后企业里人人能打开；没编辑权的人「复制一份」到自己名下（草稿），
    之后和原看板无关
    绑定筛选      给取数接口：看板上的图（或编辑器里没保存的图）+ 筛选值 → 结构化查询 + 条件
    影响面        哪些图用到了某个数据集的某些字段、指标：在哪个看板、谁的
    导出数据      每张图一个工作表（export.py）

★ 看不到的看板（别人的草稿）一律 404，不暴露它存在。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from ..access import AccessControl, Caller
from ..datasets import DatasetDef, DatasetService
from ..db.types import utcnow, uuid7
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..query import Condition, StructuredQuery
from .binding import Binding, bind
from .docs import ChartDoc, DashboardDoc, FilterDoc
from .model import BoardFilter, Chart, Dashboard, DashboardStar, Status

__all__ = [
    "Bound",
    "ChartUsage",
    "DashboardFilter",
    "DashboardRow",
    "DashboardService",
    "DashboardSummary",
    "DashboardView",
]


class DashboardView(StrEnum):
    """列表页的四个分类。"""

    ALL = "all"
    STARRED = "starred"
    MINE = "mine"
    DRAFT = "draft"


@dataclass(frozen=True)
class DashboardFilter:
    view: DashboardView = DashboardView.ALL
    group: str | None = None
    q: str = ""
    #: 只要我能改的
    editable: bool = False


@dataclass(frozen=True)
class DashboardRow:
    """列表里的一行。图表、筛选器不取，只数图表有几张。"""

    dashboard: Dashboard
    starred: bool
    charts: int


@dataclass(frozen=True)
class DashboardSummary:
    #: 每个分类有几个
    counts: dict[DashboardView, int]
    #: [(分组名, 几个)]，按名称排
    groups: list[tuple[str, int]]


@dataclass(frozen=True)
class ChartUsage:
    chart_uuid: UUID
    title: str
    dashboard_uuid: UUID
    dashboard_name: str
    owner_uid: str
    status: str


@dataclass
class Bound:
    """一张图要取的数：定义 + 看板筛选落下来的条件 + 不受影响的筛选器 + 画法。"""

    query: StructuredQuery
    conditions: list[Condition]
    skipped: list[dict[str, str]]
    view: dict[str, Any]
    title: str


class DashboardService:
    def __init__(
        self,
        session: AsyncSession,
        datasets: DatasetService,
        access: AccessControl,
    ) -> None:
        self.session = session
        self.datasets = datasets
        self.access = access

    # ── 查

    async def page(
        self,
        caller: Caller,
        flt: DashboardFilter,
        *,
        newest: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[DashboardRow], int]:
        """→ (这一页, 总数)：已发布的，加上我自己的草稿。

        默认按分组、名称排；newest 按最近更新排。
        """
        starred = _starred_by(caller)
        where = [
            _visible_to(caller),
            *_in_view(caller, starred)[flt.view],
        ]
        if flt.group is not None:
            where.append(Dashboard.group_name == flt.group)
        if needle := flt.q.strip():
            where.append(
                or_(
                    Dashboard.name.icontains(needle, autoescape=True),
                    Dashboard.description.icontains(needle, autoescape=True),
                )
            )
        # 和 Dashboard.editable_by 同一条规则：能看到的里面，管理员都能改，其他人只能改自己的
        if flt.editable and not caller.manager:
            where.append(Dashboard.owner_uid == caller.operator_uid)
        order = (
            (Dashboard.updated_at.desc(), Dashboard.id.desc())
            if newest
            else (Dashboard.group_name.nulls_last(), Dashboard.name, Dashboard.id)
        )
        rows = (
            await self.session.execute(
                select(Dashboard, starred)
                .where(*where)
                .options(raiseload(Dashboard.charts), raiseload(Dashboard.filters))
                .order_by(*order)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        total = await self.session.scalar(select(func.count()).select_from(Dashboard).where(*where))
        charts = await self._chart_counts([d.dashboard_uuid for d, _ in rows])
        return [
            DashboardRow(d, starred=bool(s), charts=charts.get(d.dashboard_uuid, 0))
            for d, s in rows
        ], int(total or 0)

    async def summary(self, caller: Caller) -> DashboardSummary:
        """列表上面的分类计数和分组下拉用。"""
        views = _in_view(caller, _starred_by(caller))
        row = (
            await self.session.execute(
                select(
                    *(
                        func.count().filter(*conds) if conds else func.count()
                        for conds in views.values()
                    )
                )
                .select_from(Dashboard)
                .where(_visible_to(caller))
            )
        ).one()
        groups = await self.session.execute(
            select(Dashboard.group_name, func.count())
            .where(_visible_to(caller), Dashboard.group_name.is_not(None))
            .group_by(Dashboard.group_name)
            .order_by(Dashboard.group_name)
        )
        return DashboardSummary(
            counts=dict(zip(views, row, strict=True)), groups=[(g, n) for g, n in groups]
        )

    async def _chart_counts(self, uuids: list[UUID]) -> dict[UUID, int]:
        if not uuids:
            return {}
        rows = await self.session.execute(
            select(Chart.dashboard_uuid, func.count())
            .where(Chart.dashboard_uuid.in_(uuids))
            .group_by(Chart.dashboard_uuid)
        )
        return {d: n for d, n in rows}

    async def get(self, caller: Caller, dashboard_uuid: UUID) -> Dashboard:
        d = await self.session.scalar(
            select(Dashboard).where(Dashboard.dashboard_uuid == dashboard_uuid)
        )
        if d is None or not d.visible_to(caller):
            raise NotFound("DASHBOARD_NOT_FOUND", "看板不存在、已被删除，或者还是别人的草稿")
        return d

    async def starred(self, caller: Caller, dashboard_uuid: UUID) -> bool:
        return (
            await self.session.scalar(
                select(DashboardStar.id).where(
                    DashboardStar.dashboard_uuid == dashboard_uuid,
                    DashboardStar.uid == caller.operator_uid,
                )
            )
        ) is not None

    # ── 建、改、删

    async def create(
        self, caller: Caller, name: str, *, group: str | None = None, description: str | None = None
    ) -> Dashboard:
        if not name.strip():
            raise Invalid("NAME_REQUIRED", "看板要有名字")
        d = Dashboard(
            dashboard_uuid=uuid7(),
            name=name.strip(),
            group_name=(group or "").strip() or None,
            description=(description or "").strip() or None,
            owner_uid=caller.operator_uid,
            status=Status.DRAFT.value,
            style={},
            row_version=1,
        )
        d.charts = []
        d.filters = []
        self.session.add(d)
        await self.session.flush()
        return d

    async def save(
        self, caller: Caller, dashboard_uuid: UUID, doc: DashboardDoc, *, expected_version: int
    ) -> Dashboard:
        """看板编辑：整份替换名字、分组、样式、图表（排版顺序、大小）和筛选器。"""
        d = await self._editable(caller, dashboard_uuid, expected_version)
        if not doc.name.strip():
            raise Invalid("NAME_REQUIRED", "看板要有名字")
        existing = {c.chart_uuid: c for c in d.charts}
        await self._check_datasets(caller, [c for c in doc.charts if _changed(c, existing)])
        charts: list[Chart] = []
        for i, c in enumerate(doc.charts):
            chart = existing.get(c.chart_uuid) if c.chart_uuid else None
            if c.chart_uuid and chart is None:
                raise NotFound("CHART_NOT_FOUND", "有一张图已被删除，请刷新后再改")
            charts.append(self._fill(chart or self._new_chart(d), c, i))
        d.charts = charts
        keep = {str(c.chart_uuid) for c in charts}
        d.filters = [
            self._fill_filter(d, _find(d.filters, f.filter_uuid), f, i, keep)
            for i, f in enumerate(doc.filters)
        ]
        d.name = doc.name.strip()
        d.description = (doc.description or "").strip() or None
        d.group_name = (doc.group or "").strip() or None
        d.style = doc.style
        d.touch()
        await self.session.flush()
        return d

    async def put_chart(
        self, caller: Caller, dashboard_uuid: UUID, doc: ChartDoc, *, expected_version: int
    ) -> Chart:
        """图表编辑器保存一张图（新图加在最后）。"""
        d = await self._editable(caller, dashboard_uuid, expected_version)
        chart = d.chart(doc.chart_uuid) if doc.chart_uuid else None
        if doc.chart_uuid and chart is None:
            raise NotFound("CHART_NOT_FOUND", "这张图已被删除")
        if chart is None or _changed(doc, {chart.chart_uuid: chart}):
            await self._check_datasets(caller, [doc])
        if chart is None:
            position = max((c.position for c in d.charts), default=-1) + 1
            chart = self._new_chart(d)
            d.charts.append(chart)
        else:
            position = chart.position
        self._fill(chart, doc, position)
        d.touch()
        await self.session.flush()
        return chart

    async def remove_chart(
        self, caller: Caller, dashboard_uuid: UUID, chart_uuid: UUID, *, expected_version: int
    ) -> None:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        chart = d.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", "这张图已被删除")
        d.charts.remove(chart)
        for f in d.filters:
            if str(chart_uuid) in (f.links or {}):
                f.links = {k: v for k, v in f.links.items() if k != str(chart_uuid)}
        d.touch()
        await self.session.flush()

    async def publish(
        self, caller: Caller, dashboard_uuid: UUID, published: bool, *, expected_version: int
    ) -> Dashboard:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        d.status = (Status.PUBLISHED if published else Status.DRAFT).value
        if published:
            d.published_at = utcnow()
        d.touch()
        await self.session.flush()
        return d

    async def delete(self, caller: Caller, dashboard_uuid: UUID) -> None:
        d = await self.get(caller, dashboard_uuid)
        if not d.editable_by(caller):
            raise Forbidden("DASHBOARD_FORBIDDEN", "只有看板的主人和报表管理员能删")
        await self.session.execute(
            delete(DashboardStar).where(DashboardStar.dashboard_uuid == dashboard_uuid)
        )
        await self.session.delete(d)
        await self.session.flush()

    async def copy(
        self, caller: Caller, dashboard_uuid: UUID, name: str | None = None
    ) -> Dashboard:
        """复制一份到自己名下（草稿），连同图表；之后和原看板没有关系。"""
        src = await self.get(caller, dashboard_uuid)
        d = Dashboard(
            dashboard_uuid=uuid7(),
            name=(name or "").strip() or f"{src.name}（副本）",
            description=src.description,
            group_name=src.group_name,
            owner_uid=caller.operator_uid,
            status=Status.DRAFT.value,
            style=dict(src.style or {}),
            copied_from=src.dashboard_uuid,
            row_version=1,
        )
        remap: dict[str, str] = {}
        charts = []
        for c in src.charts:
            new = _clone_chart(c, d.dashboard_uuid)
            remap[str(c.chart_uuid)] = str(new.chart_uuid)
            charts.append(new)
        d.charts = charts
        d.filters = [
            BoardFilter(
                filter_uuid=uuid7(),
                dashboard_uuid=d.dashboard_uuid,
                kind=f.kind,
                title=f.title,
                field_code=f.field_code,
                props=dict(f.props or {}),
                links={remap[k]: v for k, v in (f.links or {}).items() if k in remap},
                position=f.position,
            )
            for f in src.filters
        ]
        self.session.add(d)
        await self.session.flush()
        return d

    async def copy_chart_to(
        self,
        caller: Caller,
        dashboard_uuid: UUID,
        chart_uuid: UUID,
        target_uuid: UUID,
        *,
        expected_version: int,
    ) -> Chart:
        """「复制到其他看板」：拷一份加在目标看板最后。"""
        src = await self.get(caller, dashboard_uuid)
        chart = src.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", "这张图已被删除")
        target = await self._editable(caller, target_uuid, expected_version)
        new = _clone_chart(chart, target.dashboard_uuid)
        new.position = max((c.position for c in target.charts), default=-1) + 1
        target.charts.append(new)
        target.touch()
        await self.session.flush()
        return new

    async def star(self, caller: Caller, dashboard_uuid: UUID, on: bool) -> None:
        await self.get(caller, dashboard_uuid)
        await self.session.execute(
            delete(DashboardStar).where(
                DashboardStar.dashboard_uuid == dashboard_uuid,
                DashboardStar.uid == caller.operator_uid,
            )
        )
        if on:
            self.session.add(DashboardStar(dashboard_uuid=dashboard_uuid, uid=caller.operator_uid))
        await self.session.flush()

    # ── 给取数

    async def bind_saved(
        self,
        caller: Caller,
        dashboard_uuid: UUID,
        chart_uuid: UUID,
        values: dict[str, Any],
        today: date,
    ) -> tuple[Bound, DatasetDef | None]:
        d = await self.get(caller, dashboard_uuid)
        chart = d.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", "这张图已被删除")
        q = StructuredQuery.model_validate(chart.query)
        return await self._bind(
            d.filters, q, str(chart_uuid), values, today, chart.view, chart.title
        )

    async def bind_board(
        self, d: Dashboard, values: dict[str, Any], today: date
    ) -> list[tuple[Bound, DatasetDef | None]]:
        """整个看板的图一起绑，和 d.charts 的顺序一致；用到的数据集一次取齐。"""
        queries = [StructuredQuery.model_validate(c.query) for c in d.charts]
        defs = await self.datasets.definitions(list({q.dataset for q in queries}))
        return [
            self._bound(
                d.filters, q, str(c.chart_uuid), values, today, c.view, c.title, defs.get(q.dataset)
            )
            for c, q in zip(d.charts, queries, strict=True)
        ]

    async def bind_draft(
        self,
        caller: Caller,
        dashboard_uuid: UUID | None,
        q: StructuredQuery,
        values: dict[str, Any],
        today: date,
        *,
        chart_uuid: UUID | None = None,
    ) -> tuple[Bound, DatasetDef | None]:
        """编辑器里还没保存的图：按看板当前的筛选（没看板就没有条件）。"""
        filters = (await self.get(caller, dashboard_uuid)).filters if dashboard_uuid else []
        key = str(chart_uuid) if chart_uuid else None
        return await self._bind(filters, q, key, values, today, {}, "")

    async def _bind(
        self,
        filters: list[BoardFilter],
        q: StructuredQuery,
        key: str | None,
        values: dict[str, Any],
        today: date,
        view: dict[str, Any],
        title: str,
    ) -> tuple[Bound, DatasetDef | None]:
        defn = await self.datasets.definition(q.dataset)
        return self._bound(filters, q, key, values, today, view, title, defn)

    @staticmethod
    def _bound(
        filters: list[BoardFilter],
        q: StructuredQuery,
        key: str | None,
        values: dict[str, Any],
        today: date,
        view: dict[str, Any],
        title: str,
        defn: DatasetDef | None,
    ) -> tuple[Bound, DatasetDef | None]:
        if defn is None:
            return Bound(q, [], [], view, title), None
        b: Binding = bind(filters, values, key, defn, today)
        return Bound(q, b.conditions, b.skipped, view, title), defn

    # ── 影响面

    async def usage(
        self,
        dataset_uuid: UUID,
        *,
        metrics: Iterable[UUID],
        fields: Iterable[str],
    ) -> list[ChartUsage]:
        """哪些图用到了这个数据集的这些指标、字段：删字段前要看到全部，不分页。
        全企业的看板都算，含别人的草稿。"""
        want_metrics = {str(m) for m in metrics}
        want_fields = set(fields)
        rows = (
            await self.session.execute(
                select(Chart, Dashboard)
                .join(Dashboard, Dashboard.dashboard_uuid == Chart.dashboard_uuid)
                .where(Chart.dataset_uuid == dataset_uuid)
                .order_by(Dashboard.name, Chart.position)
            )
        ).all()
        out = []
        for chart, d in rows:
            q = chart.query or {}
            used_m = {str(m) for m in q.get("metrics") or []}
            used_f = {x.get("field") for x in q.get("dims") or []} | {
                x.get("field") for x in q.get("filters") or []
            }
            if used_m & want_metrics or used_f & want_fields:
                out.append(
                    ChartUsage(
                        chart.chart_uuid,
                        chart.title,
                        d.dashboard_uuid,
                        d.name,
                        d.owner_uid,
                        d.status,
                    )
                )
        return out

    async def usage_page(
        self, dataset_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[ChartUsage], int]:
        """→ (这一页, 总数)：哪些图在用这个数据集。全企业的看板都算，含别人的草稿。"""
        rows = await self.session.execute(
            select(
                Chart.chart_uuid,
                Chart.title,
                Dashboard.dashboard_uuid,
                Dashboard.name,
                Dashboard.owner_uid,
                Dashboard.status,
            )
            .join(Dashboard, Dashboard.dashboard_uuid == Chart.dashboard_uuid)
            .where(Chart.dataset_uuid == dataset_uuid)
            .order_by(Dashboard.name, Dashboard.id, Chart.position, Chart.id)
            .offset(offset)
            .limit(limit)
        )
        return [ChartUsage(*r) for r in rows], await self.charts_on(dataset_uuid)

    async def charts_on(self, dataset_uuid: UUID) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).select_from(Chart).where(Chart.dataset_uuid == dataset_uuid)
            )
            or 0
        )

    # ── 内部

    async def _editable(
        self, caller: Caller, dashboard_uuid: UUID, expected_version: int
    ) -> Dashboard:
        d = await self.get(caller, dashboard_uuid)
        if not d.editable_by(caller):
            raise Forbidden(
                "DASHBOARD_FORBIDDEN", "只有看板的主人和报表管理员能改；可以复制一份再改"
            )
        if d.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", "这个看板刚被别人改过，请刷新后再改")
        return d

    async def _check_datasets(self, caller: Caller, charts: list[ChartDoc]) -> None:
        """建图、换数据集时只能用自己能看的数据集。"""
        uuids = list({c.query.dataset for c in charts})
        defs = await self.datasets.definitions(uuids)
        # 逐个：在已经取好的权限快照里判断；碰到看不了的那个才去问找谁申请，然后就抛出去
        for u in uuids:
            defn = defs.get(u)
            if defn is None:
                raise NotFound("DATASET_NOT_FOUND", "图用到的数据集不存在或已被删除")
            await self.access.can_read(caller, defn.ref())

    def _new_chart(self, d: Dashboard) -> Chart:
        return Chart(chart_uuid=uuid7(), dashboard_uuid=d.dashboard_uuid)

    @staticmethod
    def _fill(chart: Chart, doc: ChartDoc, position: int) -> Chart:
        chart.dataset_uuid = doc.query.dataset
        chart.title = doc.title.strip()
        chart.query = doc.query.model_dump(mode="json")
        chart.view = doc.view
        chart.position = position
        chart.width = doc.width
        chart.height = doc.height
        chart.card_style = doc.card_style
        return chart

    @staticmethod
    def _fill_filter(
        d: Dashboard, f: BoardFilter | None, doc: FilterDoc, position: int, charts: set[str]
    ) -> BoardFilter:
        if not doc.title.strip():
            raise Invalid("FILTER_TITLE_REQUIRED", "筛选器要有标题")
        if doc.kind == "dimension" and not doc.field_code:
            raise Invalid("FILTER_FIELD_REQUIRED", f"维度筛选器「{doc.title}」要选一个字段")
        f = f or BoardFilter(filter_uuid=uuid7(), dashboard_uuid=d.dashboard_uuid)
        f.kind = doc.kind
        f.title = doc.title.strip()
        f.field_code = doc.field_code if doc.kind == "dimension" else None
        f.props = doc.props
        f.links = {k: v for k, v in doc.links.items() if k in charts}
        f.position = position
        return f


def _find(filters: list[BoardFilter], filter_uuid: UUID | None) -> BoardFilter | None:
    if filter_uuid is None:
        return None
    return next((f for f in filters if f.filter_uuid == filter_uuid), None)


def _changed(doc: ChartDoc, existing: dict[UUID, Chart]) -> bool:
    """新图或换了数据集的图才要核对能不能看这个数据集。"""
    if doc.chart_uuid is None or doc.chart_uuid not in existing:
        return True
    return existing[doc.chart_uuid].dataset_uuid != doc.query.dataset


def _clone_chart(c: Chart, dashboard_uuid: UUID) -> Chart:
    return Chart(
        chart_uuid=uuid7(),
        dashboard_uuid=dashboard_uuid,
        dataset_uuid=c.dataset_uuid,
        title=c.title,
        query=dict(c.query),
        view=dict(c.view),
        position=c.position,
        width=c.width,
        height=c.height,
        card_style=dict(c.card_style) if c.card_style else None,
    )


# ── 列表的条件


def _visible_to(caller: Caller) -> ColumnElement[bool]:
    """和 Dashboard.visible_to 同一条规则的 SQL 写法。"""
    return or_(
        Dashboard.status == Status.PUBLISHED.value,
        Dashboard.owner_uid == caller.operator_uid,
    )


def _starred_by(caller: Caller) -> ColumnElement[bool]:
    return (
        select(DashboardStar.id)
        .where(
            DashboardStar.dashboard_uuid == Dashboard.dashboard_uuid,
            DashboardStar.uid == caller.operator_uid,
        )
        .exists()
    )


def _in_view(
    caller: Caller, starred: ColumnElement[bool]
) -> dict[DashboardView, list[ColumnElement[bool]]]:
    return {
        DashboardView.ALL: [],
        DashboardView.STARRED: [starred],
        DashboardView.MINE: [Dashboard.owner_uid == caller.operator_uid],
        DashboardView.DRAFT: [Dashboard.status == Status.DRAFT.value],
    }
