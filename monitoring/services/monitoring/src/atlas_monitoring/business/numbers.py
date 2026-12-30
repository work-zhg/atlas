from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from .catalog import Breakdown, Catalog, Found, Table
from .definition import Picked, RuleDef
from .evaluate import slice_of
from .freshness import Freshness
from .measuring import Reading, Series, read_days, read_totals, readings, trace
from .query import FRESHNESS, READ_MAX, Slice, choices, daily, named, totals
from .warehouse import TenantReader

__all__ = ["Current", "Numbers"]


@dataclass(frozen=True)
class Current:
    readings: list[Reading]
    count: int

    @property
    def cut(self) -> bool:
        return self.count > READ_MAX


class Numbers:
    def __init__(self, db: TenantReader, catalog: Catalog) -> None:
        self._db = db
        self._catalog = catalog

    async def day(self, table: Table) -> date | None:
        fresh = Freshness.read(await self._db.rows(FRESHNESS))
        return fresh.within(self._catalog.names).day(table.table)

    async def now(
        self, d: RuleDef, found: Found, day: date, known: Mapping[str, str] | None = None
    ) -> Current:
        piece, columns = slice_of(d, found), sorted(found.metric.columns)
        rows = await self._db.rows(totals(piece, columns, day))
        if len(rows) > READ_MAX:
            return Current([], len(rows))
        values = readings(d, found.metric, read_totals(piece, columns, rows), known)
        return Current(values, len(values))

    async def trace(self, d: RuleDef, found: Found, day: date, key: str) -> Series:
        columns = sorted(found.metric.columns)
        only = key if d.group else None
        rows = await self._db.rows(daily(slice_of(d, found), columns, day, only))
        return trace(found.metric, d.span, read_days(columns, rows), day)

    async def choices(
        self, table: Table, dimension: Breakdown, day: date, search: str
    ) -> list[Picked]:
        return _picks(await self._db.rows(choices(table, dimension, day, search)))

    async def named(
        self, table: Table, dimension: Breakdown, day: date, names: Sequence[str]
    ) -> list[Picked]:
        return _picks(await self._db.rows(named(table, dimension, day, names)))

    async def silent(self, found: Found, day: date) -> list[str]:
        gap = found.metric.gap
        dimension = found.table.dimension(gap.dimension) if gap else None
        if gap is None or dimension is None:
            return []
        piece = Slice(found.table, dimension)
        columns = sorted({*found.metric.columns, *gap.happened})
        rows = await self._db.rows(totals(piece, columns, day))
        return [
            one.name
            for one in read_totals(piece, columns, rows[:READ_MAX])
            if not found.metric.measure(one.month) and any(one.month[c] for c in gap.happened)
        ]


def _picks(rows: Iterable[tuple[Any, ...]]) -> list[Picked]:
    return [Picked(key=str(k), name=str(name or k)) for k, name in rows if k is not None]
