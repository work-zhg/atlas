from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import localize, localize_all, utcnow, uuid7
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller
from ..datasets import DatasetDef, DatasetService
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..naming import PRESETS
from ..query import Condition, StructuredQuery
from .binding import Binding, FilterBinding, SkippedFilter
from .docs import ChartDoc, DashboardDoc, FilterDoc
from .model import BoardFilter, Chart, Dashboard, Status
from .repository import (
    ChartOn,
    DashboardFilter,
    DashboardRepository,
    DashboardRow,
    DashboardSummary,
    DashboardView,
)

__all__ = [
    "Bound",
    "ChartUsage",
    "DashboardFilter",
    "DashboardRow",
    "DashboardService",
    "DashboardSummary",
    "DashboardView",
]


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
    query: StructuredQuery
    conditions: list[Condition]
    skipped: list[SkippedFilter]
    view: dict[str, Any]
    title: str


class DashboardService:
    def __init__(
        self,
        session: AsyncSession,
        datasets: DatasetService,
        access: AccessControl,
    ) -> None:
        self.repo = DashboardRepository(session)
        self.datasets = datasets
        self.access = access

    async def page(
        self,
        caller: Caller,
        flt: DashboardFilter,
        *,
        newest: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[DashboardRow], int]:
        return await self.repo.page(caller, flt, newest=newest, offset=offset, limit=limit)

    async def summary(self, caller: Caller) -> DashboardSummary:
        return await self.repo.summary(caller)

    async def get(self, caller: Caller, dashboard_uuid: UUID) -> Dashboard:
        d = await self.repo.get(dashboard_uuid)
        if d is None or not d.visible_to(caller):
            raise NotFound("DASHBOARD_NOT_FOUND", t("dashboard.missing"))
        return d

    async def starred(self, caller: Caller, dashboard_uuid: UUID) -> bool:
        return await self.repo.starred(dashboard_uuid, caller.operator_uid)

    async def create(
        self, caller: Caller, name: str, *, group: str | None = None, description: str | None = None
    ) -> Dashboard:
        if not name.strip():
            raise Invalid("NAME_REQUIRED", t("dashboard.nameRequired"))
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
        await self.repo.add(d)
        return d

    async def save(
        self,
        caller: Caller,
        dashboard_uuid: UUID,
        doc: DashboardDoc,
        *,
        expected_version: int,
        minted: Collection[UUID] = (),
    ) -> Dashboard:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        if not doc.name.strip():
            raise Invalid("NAME_REQUIRED", t("dashboard.nameRequired"))
        existing = {c.chart_uuid: c for c in d.charts}
        await self._check_datasets(caller, [c for c in doc.charts if _changed(c, existing)])
        charts: list[Chart] = []
        for i, c in enumerate(doc.charts):
            chart = existing.get(c.chart_uuid) if c.chart_uuid else None
            if c.chart_uuid and chart is None and c.chart_uuid not in minted:
                raise NotFound("CHART_NOT_FOUND", t("chart.gone"))
            charts.append(self._fill(chart or self._new_chart(d, c.chart_uuid), c, i))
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
        await self.repo.flush()
        return d

    async def put_chart(
        self, caller: Caller, dashboard_uuid: UUID, doc: ChartDoc, *, expected_version: int
    ) -> Chart:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        chart = d.chart(doc.chart_uuid) if doc.chart_uuid else None
        if doc.chart_uuid and chart is None:
            raise NotFound("CHART_NOT_FOUND", t("chart.deleted"))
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
        await self.repo.flush()
        return chart

    async def remove_chart(
        self, caller: Caller, dashboard_uuid: UUID, chart_uuid: UUID, *, expected_version: int
    ) -> None:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        chart = d.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", t("chart.deleted"))
        d.charts.remove(chart)
        for f in d.filters:
            if str(chart_uuid) in (f.links or {}):
                f.links = {k: v for k, v in f.links.items() if k != str(chart_uuid)}
        d.touch()
        await self.repo.flush()

    async def publish(
        self, caller: Caller, dashboard_uuid: UUID, published: bool, *, expected_version: int
    ) -> Dashboard:
        d = await self._editable(caller, dashboard_uuid, expected_version)
        d.status = (Status.PUBLISHED if published else Status.DRAFT).value
        if published:
            d.published_at = utcnow()
        d.touch()
        await self.repo.flush()
        return d

    async def delete(self, caller: Caller, dashboard_uuid: UUID) -> None:
        d = await self.get(caller, dashboard_uuid)
        _own(d)
        if not d.editable_by(caller):
            raise Forbidden("DASHBOARD_FORBIDDEN", t("dashboard.whoCanDelete"))
        await self.repo.delete(d)

    async def copy(
        self, caller: Caller, dashboard_uuid: UUID, name: str | None = None
    ) -> Dashboard:
        src = await self.get(caller, dashboard_uuid)
        d = Dashboard(
            dashboard_uuid=uuid7(),
            name=(name or "").strip() or localize(t("dashboard.copyOf", name=src.shown)),
            description=_own_words(src.description, src.preset),
            group_name=_own_words(src.group_name, src.preset),
            owner_uid=caller.operator_uid,
            status=Status.DRAFT.value,
            style=dict(src.style or {}),
            copied_from=src.dashboard_uuid,
            row_version=1,
        )
        remap: dict[str, str] = {}
        charts = []
        for c in src.charts:
            new = _clone_chart(c, d.dashboard_uuid, src.preset)
            remap[str(c.chart_uuid)] = str(new.chart_uuid)
            charts.append(new)
        d.charts = charts
        d.filters = [
            BoardFilter(
                filter_uuid=uuid7(),
                dashboard_uuid=d.dashboard_uuid,
                kind=f.kind,
                title=_own_words(f.title, src.preset),
                field_code=f.field_code,
                props=dict(f.props or {}),
                links={remap[k]: v for k, v in (f.links or {}).items() if k in remap},
                position=f.position,
            )
            for f in src.filters
        ]
        await self.repo.add(d)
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
        src = await self.get(caller, dashboard_uuid)
        chart = src.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", t("chart.deleted"))
        target = await self._editable(caller, target_uuid, expected_version)
        new = _clone_chart(chart, target.dashboard_uuid, src.preset)
        new.position = max((c.position for c in target.charts), default=-1) + 1
        target.charts.append(new)
        target.touch()
        await self.repo.flush()
        return new

    async def star(self, caller: Caller, dashboard_uuid: UUID, on: bool) -> None:
        await self.get(caller, dashboard_uuid)
        if on:
            await self.repo.star(dashboard_uuid, caller.operator_uid)
        else:
            await self.repo.unstar(dashboard_uuid, caller.operator_uid)

    async def bind_saved(
        self,
        caller: Caller,
        dashboard_uuid: UUID,
        chart_uuid: UUID,
        values: dict[str, Any],
        now: datetime,
    ) -> tuple[Bound, DatasetDef | None]:
        d = await self.get(caller, dashboard_uuid)
        chart = d.chart(chart_uuid)
        if chart is None:
            raise NotFound("CHART_NOT_FOUND", t("chart.deleted"))
        q = StructuredQuery.model_validate(chart.query)
        title = PRESETS.shown(chart.title, d.preset)
        return await self._bind(
            d.filters, q, str(chart_uuid), values, now, chart.view, title, d.preset
        )

    async def bind_board(
        self, d: Dashboard, values: dict[str, Any], now: datetime
    ) -> list[tuple[Bound, DatasetDef | None]]:
        queries = [StructuredQuery.model_validate(c.query) for c in d.charts]
        defs = await self.datasets.definitions(list({q.dataset for q in queries}))
        return [
            self._bound(
                d.filters,
                q,
                str(c.chart_uuid),
                values,
                now,
                c.view,
                PRESETS.shown(c.title, d.preset),
                defs.get(q.dataset),
                d.preset,
            )
            for c, q in zip(d.charts, queries, strict=True)
        ]

    async def bind_draft(
        self,
        caller: Caller,
        dashboard_uuid: UUID | None,
        q: StructuredQuery,
        values: dict[str, Any],
        now: datetime,
        *,
        chart_uuid: UUID | None = None,
    ) -> tuple[Bound, DatasetDef | None]:
        d = await self.get(caller, dashboard_uuid) if dashboard_uuid else None
        key = str(chart_uuid) if chart_uuid else None
        return await self._bind(
            d.filters if d else [], q, key, values, now, {}, "", d.preset if d else None
        )

    async def _bind(
        self,
        filters: list[BoardFilter],
        q: StructuredQuery,
        key: str | None,
        values: dict[str, Any],
        now: datetime,
        view: dict[str, Any],
        title: str,
        preset: str | None,
    ) -> tuple[Bound, DatasetDef | None]:
        defn = await self.datasets.definition(q.dataset)
        return self._bound(filters, q, key, values, now, view, title, defn, preset)

    @staticmethod
    def _bound(
        filters: list[BoardFilter],
        q: StructuredQuery,
        key: str | None,
        values: dict[str, Any],
        now: datetime,
        view: dict[str, Any],
        title: str,
        defn: DatasetDef | None,
        preset: str | None,
    ) -> tuple[Bound, DatasetDef | None]:
        if defn is None:
            return Bound(q, [], [], view, title), None
        b: Binding = FilterBinding.bind(filters, values, key, defn, now, preset)
        return Bound(q, b.conditions, b.skipped, view, title), defn

    async def usage(
        self,
        dataset_uuid: UUID,
        *,
        metrics: Iterable[UUID],
        fields: Iterable[str],
    ) -> list[ChartUsage]:
        want_metrics = {str(m) for m in metrics}
        want_fields = set(fields)
        out = []
        for row in await self.repo.charts_on(dataset_uuid):
            q = row.chart.query or {}
            used_m = {str(m) for m in q.get("metrics") or []}
            used_f = {x.get("field") for x in q.get("dims") or []} | {
                x.get("field") for x in q.get("filters") or []
            }
            if used_m & want_metrics or used_f & want_fields:
                out.append(_usage(row))
        return out

    async def usage_page(
        self, dataset_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[ChartUsage], int]:
        rows = await self.repo.charts_on(dataset_uuid, offset=offset, limit=limit)
        return [_usage(r) for r in rows], await self.charts_on(dataset_uuid)

    async def charts_on(self, dataset_uuid: UUID) -> int:
        return await self.repo.count_charts_on(dataset_uuid)

    @staticmethod
    def must_edit(caller: Caller, d: Dashboard) -> None:
        _own(d)
        if not d.editable_by(caller):
            raise Forbidden("DASHBOARD_FORBIDDEN", t("dashboard.whoCanEdit"))

    async def _editable(
        self, caller: Caller, dashboard_uuid: UUID, expected_version: int
    ) -> Dashboard:
        d = await self.get(caller, dashboard_uuid)
        self.must_edit(caller, d)
        if d.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", t("dashboard.changed"))
        return d

    async def _check_datasets(self, caller: Caller, charts: list[ChartDoc]) -> None:
        uuids = list({c.query.dataset for c in charts})
        defs = await self.datasets.definitions(uuids)
        # 逐个：在已经取好的权限快照里判断；碰到看不了的那个才去问找谁申请，然后就抛出去
        for u in uuids:
            defn = defs.get(u)
            if defn is None:
                raise NotFound("DATASET_NOT_FOUND", t("chart.noDataset"))
            await self.access.can_read(caller, defn.ref())

    def _new_chart(self, d: Dashboard, chart_uuid: UUID | None = None) -> Chart:
        return Chart(chart_uuid=chart_uuid or uuid7(), dashboard_uuid=d.dashboard_uuid)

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
            raise Invalid("FILTER_TITLE_REQUIRED", t("filter.titleRequired"))
        if doc.kind == "dimension" and not doc.field_code:
            raise Invalid("FILTER_FIELD_REQUIRED", t("filter.fieldRequired", filter=doc.title))
        f = f or BoardFilter(filter_uuid=uuid7(), dashboard_uuid=d.dashboard_uuid)
        f.kind = doc.kind
        f.title = doc.title.strip()
        f.field_code = doc.field_code if doc.kind == "dimension" else None
        f.props = doc.props
        f.links = {k: v for k, v in doc.links.items() if k in charts}
        f.position = position
        return f


def _own(d: Dashboard) -> None:
    if d.preset is not None:
        raise Forbidden("PRESET_READONLY", t("dashboard.preset", name=d.shown))


def _usage(row: ChartOn) -> ChartUsage:
    return ChartUsage(
        row.chart.chart_uuid,
        PRESETS.shown(row.chart.title, row.preset),
        row.dashboard_uuid,
        PRESETS.shown(row.dashboard_name, row.preset),
        row.owner_uid,
        row.status,
    )


def _find(filters: list[BoardFilter], filter_uuid: UUID | None) -> BoardFilter | None:
    if filter_uuid is None:
        return None
    return next((f for f in filters if f.filter_uuid == filter_uuid), None)


def _changed(doc: ChartDoc, existing: dict[UUID, Chart]) -> bool:
    if doc.chart_uuid is None or doc.chart_uuid not in existing:
        return True
    return existing[doc.chart_uuid].dataset_uuid != doc.query.dataset


def _own_words[T: str | None](stored: T, preset: str | None) -> T:
    return localize_all(PRESETS.shown(stored, preset))


def _clone_chart(c: Chart, dashboard_uuid: UUID, preset: str | None = None) -> Chart:
    return Chart(
        chart_uuid=uuid7(),
        dashboard_uuid=dashboard_uuid,
        dataset_uuid=c.dataset_uuid,
        title=_own_words(c.title, preset),
        query=dict(c.query),
        view=dict(localize_all(PRESETS.shown_in(c.view, preset))),
        position=c.position,
        width=c.width,
        height=c.height,
        card_style=dict(c.card_style) if c.card_style else None,
    )
