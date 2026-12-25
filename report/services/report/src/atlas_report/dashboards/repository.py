"""DashboardRepository：读写 rp_dashboard、rp_chart、rp_filter（整个看板一起存）和 rp_dashboard_star
（按当前企业自动过滤）。

★ 列表的条件（看得见哪些、在哪个分类里）也在这里，全部在库里过滤：翻页、总数、分类计数才对得上。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from ..access import Caller
from .model import Chart, Dashboard, DashboardStar, Status

__all__ = [
    "ChartOn",
    "DashboardFilter",
    "DashboardRepository",
    "DashboardRow",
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
class ChartOn:
    """用到某个数据集的一张图，和它所在看板的几项。"""

    chart: Chart
    dashboard_uuid: UUID
    dashboard_name: str
    owner_uid: str
    status: str


class DashboardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def flush(self) -> None:
        await self._session.flush()

    # ───────────────────────────── 看板

    async def get(self, dashboard_uuid: UUID) -> Dashboard | None:
        return await self._session.scalar(
            select(Dashboard).where(Dashboard.dashboard_uuid == dashboard_uuid)
        )

    async def add(self, dashboard: Dashboard) -> None:
        self._session.add(dashboard)
        await self._session.flush()

    async def delete(self, dashboard: Dashboard) -> None:
        """连同大家的收藏。"""
        await self._session.execute(
            delete(DashboardStar).where(DashboardStar.dashboard_uuid == dashboard.dashboard_uuid)
        )
        await self._session.delete(dashboard)
        await self._session.flush()

    # ───────────────────────────── 列表

    async def page(
        self, caller: Caller, flt: DashboardFilter, *, newest: bool, offset: int, limit: int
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
        # 和 Dashboard.editable_by 同一条规则：能看到的里面，管理员都能改，其他人只能改自己的；
        # 系统预置的谁都不能改
        if flt.editable:
            where.append(Dashboard.preset.is_(None))
            if not caller.manager:
                where.append(Dashboard.owner_uid == caller.operator_uid)
        order = (
            (Dashboard.updated_at.desc(), Dashboard.id.desc())
            if newest
            else (Dashboard.group_name.nulls_last(), Dashboard.name, Dashboard.id)
        )
        rows = (
            await self._session.execute(
                select(Dashboard, starred)
                .where(*where)
                .options(raiseload(Dashboard.charts), raiseload(Dashboard.filters))
                .order_by(*order)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        total = await self._session.scalar(
            select(func.count()).select_from(Dashboard).where(*where)
        )
        charts = await self._chart_counts([d.dashboard_uuid for d, _ in rows])
        return [
            DashboardRow(d, starred=bool(s), charts=charts.get(d.dashboard_uuid, 0))
            for d, s in rows
        ], int(total or 0)

    async def summary(self, caller: Caller) -> DashboardSummary:
        """列表上面的分类计数和分组下拉用。"""
        views = _in_view(caller, _starred_by(caller))
        row = (
            await self._session.execute(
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
        groups = await self._session.execute(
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
        rows = await self._session.execute(
            select(Chart.dashboard_uuid, func.count())
            .where(Chart.dashboard_uuid.in_(uuids))
            .group_by(Chart.dashboard_uuid)
        )
        return {d: n for d, n in rows}

    # ───────────────────────────── 收藏

    async def starred(self, dashboard_uuid: UUID, uid: str) -> bool:
        return (
            await self._session.scalar(
                select(DashboardStar.id).where(
                    DashboardStar.dashboard_uuid == dashboard_uuid, DashboardStar.uid == uid
                )
            )
        ) is not None

    async def star(self, dashboard_uuid: UUID, uid: str) -> None:
        """已经收藏过的先去掉再记，重复点也只有一条。"""
        await self.unstar(dashboard_uuid, uid)
        self._session.add(DashboardStar(dashboard_uuid=dashboard_uuid, uid=uid))
        await self._session.flush()

    async def unstar(self, dashboard_uuid: UUID, uid: str) -> None:
        await self._session.execute(
            delete(DashboardStar).where(
                DashboardStar.dashboard_uuid == dashboard_uuid, DashboardStar.uid == uid
            )
        )

    # ───────────────────────────── 按数据集查用到它的图

    async def charts_on(
        self, dataset_uuid: UUID, *, offset: int = 0, limit: int | None = None
    ) -> list[ChartOn]:
        """全企业的看板都算，含别人的草稿。"""
        rows = await self._session.execute(
            select(
                Chart,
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
        return [ChartOn(*r) for r in rows]

    async def count_charts_on(self, dataset_uuid: UUID) -> int:
        n = await self._session.scalar(
            select(func.count()).select_from(Chart).where(Chart.dataset_uuid == dataset_uuid)
        )
        return int(n or 0)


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
