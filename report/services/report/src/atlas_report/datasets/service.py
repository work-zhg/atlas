from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from atlas_base import localize, uuid7
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from ..access import AccessControl, Caller, Visibility
from ..connections import DbError
from ..errors import Conflict, Forbidden, Invalid, NotFound, SourceUnreachable
from ..i18n import t
from ..sources import Column, Found, Language, Origin, Place, SourceReader
from .draft import DatasetDraft, MetricDraft
from .expr import ExprError
from .model import (
    Dataset,
    DatasetDef,
    DatasetField,
    FieldDef,
    FieldKind,
    Metric,
    TimeGrain,
    kind_of,
)
from .promql import TIME_FIELD, Rollup
from .repository import DatasetFilter, DatasetRepository
from .rights import EditRule
from .workbench import WRONG_QUERY, Measured, Workbench

__all__ = ["DatasetService", "fields_of"]


class DatasetService:
    def __init__(
        self,
        session: AsyncSession,
        reader: SourceReader,
        bench: Workbench,
        access: AccessControl,
        rule: EditRule,
    ) -> None:
        self.repo = DatasetRepository(session)
        self.reader = reader
        self.bench = bench
        self.access = access
        self.rule = rule

    async def page(
        self, flt: DatasetFilter, *, newest: bool = False, offset: int = 0, limit: int = 20
    ) -> tuple[list[Dataset], int]:
        return await self.repo.page(flt, newest=newest, offset=offset, limit=limit)

    async def per_connection(self) -> dict[UUID, int]:
        return await self.repo.per_connection()

    async def get(self, dataset_uuid: UUID) -> Dataset:
        ds = await self.repo.get(dataset_uuid)
        if ds is None:
            raise NotFound("DATASET_NOT_FOUND", t("dataset.missing"))
        return ds

    async def definition(self, dataset_uuid: UUID) -> DatasetDef | None:
        ds = await self.repo.get(dataset_uuid)
        return DatasetDef.of(ds) if ds is not None else None

    async def definitions(self, uuids: list[UUID]) -> dict[UUID, DatasetDef]:
        return {d.dataset_uuid: DatasetDef.of(d) for d in await self.repo.many(uuids)}

    async def place(self, caller: Caller, origin: Origin, conn_uuid: UUID | None) -> Place:
        self.access.require_manager(caller)
        if origin is Origin.METRICS:
            self.access.require_platform(caller)
        return await self.reader.place(origin, conn_uuid)

    async def run(self, caller: Caller, place: Place, query: str) -> Found:
        try:
            return await self.bench.run(caller.asker, place, query)
        except ExprError as exc:
            raise Invalid("SQL_REFUSED", exc.message, line=0) from exc
        except DbError as exc:
            raise _refused(place, exc) from exc

    async def measure(
        self,
        caller: Caller,
        place: Place,
        query: str,
        fields: Sequence[FieldDef],
        metrics: Sequence[MetricDraft],
    ) -> list[Measured]:
        try:
            return await self.bench.measure(caller.asker, place, query, fields, metrics)
        except DbError as exc:
            raise _refused(place, exc) from exc

    async def create(self, caller: Caller, draft: DatasetDraft) -> Dataset:
        place = await self.place(caller, draft.origin, draft.conn_uuid)
        ds = Dataset(
            dataset_uuid=uuid7(),
            origin=draft.origin.value,
            conn_uuid=place.conn_uuid,
            lang=place.language.value,
            created_by=caller.operator_uid,
            row_version=0,
            fields=[],
            metrics=[],
        )
        await self._fill(caller, place, ds, draft)
        self.repo.add(ds)
        await self._saved(ds)
        if ds.visibility == Visibility.PRIVATE.value:
            await self.access.register(caller, ds.dataset_uuid, ds.name)
        return ds

    async def replace(
        self, caller: Caller, dataset_uuid: UUID, draft: DatasetDraft, *, expected_version: int
    ) -> Dataset:
        ds = await self.get(dataset_uuid)
        await self.rule.check(caller, ds)
        if ds.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", t("dataset.changed"))
        place = await self.place(caller, draft.origin, draft.conn_uuid)
        if draft.origin.value != ds.origin or place.language.value != ds.lang:
            raise Invalid("ORIGIN_FIXED", t("dataset.originFixed"))
        was, name = Visibility(ds.visibility), ds.name
        opened = was is Visibility.PRIVATE and draft.visibility is Visibility.PUBLIC
        if opened and not caller.snapshot.owns(ds.ref()):
            raise Forbidden("OWNER_ONLY", t("dataset.ownerOnly"))
        await self._fill(caller, place, ds, draft)
        await self._saved(ds)
        if opened:
            await self.access.unregister(caller, ds.dataset_uuid)
        elif was is Visibility.PUBLIC and draft.visibility is Visibility.PRIVATE:
            await self.access.register(caller, ds.dataset_uuid, ds.name)
        elif was is Visibility.PRIVATE and ds.name != name:
            await self.access.rename(caller, ds.dataset_uuid, ds.name)
        return ds

    async def delete(self, caller: Caller, dataset_uuid: UUID) -> None:
        ds = await self.get(dataset_uuid)
        await self.rule.removable(caller, ds)
        private = ds.visibility == Visibility.PRIVATE.value
        await self.repo.delete(ds)
        if private:
            await self.access.unregister(caller, dataset_uuid)

    async def _fill(self, caller: Caller, place: Place, ds: Dataset, draft: DatasetDraft) -> None:
        draft.checked(place.language)
        name = draft.name.strip()
        if name != ds.name and await self.repo.by_name(name) is not None:
            raise Conflict("NAME_TAKEN", t("dataset.nameTaken", name=name))
        found: Found | None = None
        if place.language is Language.PROMQL:
            fields = [_time_field(ds)]
        else:
            found = await self.run(caller, place, draft.query)
            fields = fields_of(found.columns, draft.labels, ds)
        measured = await self.measure(caller, place, draft.query, fields, draft.metrics)
        for given, m in zip(draft.metrics, measured, strict=True):
            if m.error:
                said = t("metric.wrong", metric=given.name.strip(), problem=m.error)
                raise Invalid("EXPR_INVALID", said, metric=given.name.strip(), pos=m.pos)
        if found is None:
            fields = [*fields, *_label_fields(ds, measured)]
            ds.time_field, ds.time_grain = TIME_FIELD, TimeGrain.MINUTE.value
        else:
            ds.query_text, ds.views = draft.query.strip(), [v.name for v in found.views]
            _timed(ds, fields, found)
        if place.origin is Origin.OWN:
            ds.conn_uuid = place.conn_uuid
        ds.metrics = [
            _metric(ds, i, given, m, fields)
            for i, (given, m) in enumerate(zip(draft.metrics, measured, strict=True))
        ]
        ds.fields = [_stored(ds, i, f) for i, f in enumerate(fields)]
        ds.name, ds.visibility = name, draft.visibility.value
        ds.touch()

    async def _saved(self, ds: Dataset) -> None:
        try:
            await self.repo.save()
        except StaleDataError as exc:
            raise Conflict("VERSION_CONFLICT", t("dataset.changed")) from exc


def _refused(place: Place, exc: DbError) -> Exception:
    if exc.kind in WRONG_QUERY:
        return Invalid("SQL_REFUSED", exc.message, line=0)
    shown = place.conn.shown if place.conn is not None else t("source.metrics")
    return SourceUnreachable(shown, exc.message)


def fields_of(
    columns: Sequence[Column], labels: Mapping[str, str], ds: Dataset | None = None
) -> list[FieldDef]:
    codes = [c.name for c in columns]
    if twice := next((c for c in codes if codes.count(c) > 1), None):
        raise Invalid("DUPLICATE_COLUMN", t("dataset.columnRepeated", column=twice))
    out, used = [], set[str]()
    for c in columns:
        held = ds.field(c.name) if ds is not None else None
        given = (labels.get(c.name) or "").strip()
        label = given or (held.label if held is not None else localize(c.title)) or c.name
        if label in used:
            raise Invalid("DUPLICATE_LABEL", t("dataset.labelRepeated", label=label))
        used.add(label)
        order_by = held.order_by if held is not None and held.order_by in codes else None
        hidden = held is not None and held.hidden
        out.append(FieldDef(c.name, label, kind_of(c.db_type), hidden, order_by, c.db_type))
    return out


def _time_field(ds: Dataset) -> FieldDef:
    held = ds.field(TIME_FIELD)
    label = held.label if held is not None else localize(t("preset.time"))
    return FieldDef(TIME_FIELD, label, FieldKind.TIME, False, None, "")


def _label_fields(ds: Dataset, measured: Sequence[Measured]) -> list[FieldDef]:
    held = {f.code: f for f in ds.fields if f.code != TIME_FIELD}
    seen = dict.fromkeys([*held, *(label for m in measured for label in m.labels)])
    return [
        FieldDef(
            code,
            held[code].label if code in held else code,
            FieldKind.DIMENSION,
            code in held and held[code].hidden,
            None,
            "",
        )
        for code in seen
    ]


def _stored(ds: Dataset, position: int, wanted: FieldDef) -> DatasetField:
    f = ds.field(wanted.code) or DatasetField(dataset_uuid=ds.dataset_uuid, code=wanted.code)
    f.label, f.kind, f.db_type = wanted.label, wanted.kind.value, wanted.db_type
    f.hidden, f.order_by, f.position = wanted.hidden, wanted.order_by, position
    return f


def _timed(ds: Dataset, fields: Sequence[FieldDef], found: Found) -> None:
    times = [f.code for f in fields if f.kind is FieldKind.TIME]
    if ds.time_field in times and ds.time_grain is not None:
        return
    ds.time_field = times[0] if times else None
    if ds.time_field is None:
        ds.time_grain = None
        return
    at = next(i for i, c in enumerate(found.columns) if c.name == ds.time_field)
    seen = {day for row in found.rows if (day := _day(row[at])) is not None}
    monthly = len(seen) > 1 and all(day.day == 1 for day in seen)
    ds.time_grain = (TimeGrain.MONTH if monthly else TimeGrain.DAY).value


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _metric(
    ds: Dataset,
    position: int,
    given: MetricDraft,
    measured: Measured,
    fields: Sequence[FieldDef],
) -> Metric:
    assert measured.expr is not None
    expr, unit = measured.expr.text(), given.unit.strip()
    held = ds.metric(given.metric_uuid) if given.metric_uuid else None
    if given.metric_uuid and held is None:
        raise NotFound("METRIC_NOT_FOUND", t("metric.missing"))
    m = held or Metric(dataset_uuid=ds.dataset_uuid, metric_uuid=uuid7())
    if held is None or (m.expr_text, m.unit) != (expr, unit):
        m.data_type = measured.data_type(unit, fields).value
    m.name, m.expr_text, m.unit, m.position = given.name.strip(), expr, unit, position
    if ds.from_promql:
        m.rollup = (given.rollup or Rollup(m.rollup or Rollup.MAX)).value
    return m
