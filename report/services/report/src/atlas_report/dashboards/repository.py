from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from ..access import Caller
from ..naming import PRESETS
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
    editable: bool = False
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class DashboardRow:
    dashboard: Dashboard
    starred: bool
    charts: int


@dataclass(frozen=True)
class DashboardSummary:
    counts: dict[DashboardView, int]
    groups: list[tuple[str, int, bool]]


@dataclass(frozen=True)
class ChartOn:
    chart: Chart
    dashboard_uuid: UUID
    dashboard_name: str
    owner_uid: str
    status: str
    preset: str | None


class DashboardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def flush(self) -> None:
        await self._session.flush()

    async def get(self, dashboard_uuid: UUID) -> Dashboard | None:
        return await self._session.scalar(
            select(Dashboard).where(Dashboard.dashboard_uuid == dashboard_uuid)
        )

    async def named(self, caller: Caller, name: str, *, limit: int = 10) -> list[Dashboard]:
        rows = await self._session.scalars(
            select(Dashboard)
            .where(_visible_to(caller), Dashboard.name == name)
            .order_by(Dashboard.updated_at.desc(), Dashboard.id.desc())
            .limit(limit)
        )
        return list(rows)

    async def owned(self, caller: Caller, name: str) -> list[Dashboard]:
        rows = await self._session.scalars(
            select(Dashboard)
            .where(Dashboard.owner_uid == caller.operator_uid, Dashboard.name == name)
            .order_by(Dashboard.id.desc())
        )
        return list(rows)

    async def add(self, dashboard: Dashboard) -> None:
        self._session.add(dashboard)
        await self._session.flush()

    async def delete(self, dashboard: Dashboard) -> None:
        await self._session.execute(
            delete(DashboardStar).where(DashboardStar.dashboard_uuid == dashboard.dashboard_uuid)
        )
        await self._session.delete(dashboard)
        await self._session.flush()

    async def page(
        self, caller: Caller, flt: DashboardFilter, *, newest: bool, offset: int, limit: int
    ) -> tuple[list[DashboardRow], int]:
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
                    Dashboard.preset.is_not(None) & Dashboard.name.in_(PRESETS.like(needle)),
                )
            )
        where += [_mentions(word) for word in flt.words]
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
            select(Dashboard.group_name, func.count(), func.count(Dashboard.preset) > 0)
            .where(_visible_to(caller), Dashboard.group_name.is_not(None))
            .group_by(Dashboard.group_name)
            .order_by(Dashboard.group_name)
        )
        return DashboardSummary(
            counts=dict(zip(views, row, strict=True)), groups=[(g, n, own) for g, n, own in groups]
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

    async def starred(self, dashboard_uuid: UUID, uid: str) -> bool:
        return (
            await self._session.scalar(
                select(DashboardStar.id).where(
                    DashboardStar.dashboard_uuid == dashboard_uuid, DashboardStar.uid == uid
                )
            )
        ) is not None

    async def star(self, dashboard_uuid: UUID, uid: str) -> None:
        await self.unstar(dashboard_uuid, uid)
        self._session.add(DashboardStar(dashboard_uuid=dashboard_uuid, uid=uid))
        await self._session.flush()

    async def unstar(self, dashboard_uuid: UUID, uid: str) -> None:
        await self._session.execute(
            delete(DashboardStar).where(
                DashboardStar.dashboard_uuid == dashboard_uuid, DashboardStar.uid == uid
            )
        )

    async def charts_on(
        self, dataset_uuid: UUID, *, offset: int = 0, limit: int | None = None
    ) -> list[ChartOn]:
        rows = await self._session.execute(
            select(
                Chart,
                Dashboard.dashboard_uuid,
                Dashboard.name,
                Dashboard.owner_uid,
                Dashboard.status,
                Dashboard.preset,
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


def _visible_to(caller: Caller) -> ColumnElement[bool]:
    return or_(
        Dashboard.status == Status.PUBLISHED.value,
        Dashboard.owner_uid == caller.operator_uid,
    )


def _mentions(word: str) -> ColumnElement[bool]:
    in_charts = (
        select(Chart.id)
        .where(
            Chart.dashboard_uuid == Dashboard.dashboard_uuid,
            Chart.title.icontains(word, autoescape=True),
        )
        .exists()
    )
    return or_(
        Dashboard.name.icontains(word, autoescape=True),
        Dashboard.description.icontains(word, autoescape=True),
        Dashboard.group_name.icontains(word, autoescape=True),
        Dashboard.preset.is_not(None) & Dashboard.name.in_(PRESETS.like(word)),
        in_charts,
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
