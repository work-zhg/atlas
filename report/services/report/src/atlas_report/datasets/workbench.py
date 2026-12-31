from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Final

from atlas_base import utcnow
from atlas_dataviews import Asker, SqlRefused, ViewPermit

from ..connections import DbError, DbErrorKind, PromSession, Series
from ..i18n import t
from ..sources import Column, Found, Language, Place, SourceReader
from .draft import MetricDraft
from .expr import ExprError, FieldLike, MetricExpr, suggest_type
from .model import DataType
from .promql import METRIC_TAG, PromExpr, Rollup, labels_of, together
from .sql import metric_sql

__all__ = ["ROWS_SHOWN", "WRONG_QUERY", "Measured", "Workbench"]

ROWS_SHOWN: Final = 100
WRONG_QUERY: Final = frozenset(
    {
        DbErrorKind.BAD_QUERY,
        DbErrorKind.FAILED,
        DbErrorKind.MISSING_COLUMN,
        DbErrorKind.MISSING_TABLE,
    }
)
_BYTES = frozenset({"b", "byte", "bytes", "字节"})

type _Expr = MetricExpr | PromExpr


@dataclass(frozen=True)
class Measured:
    value: Any = None
    objects: int | None = None
    labels: tuple[str, ...] = ()
    expr: _Expr | None = None
    error: str = ""
    pos: int = 0

    def data_type(self, unit: str, fields: Sequence[FieldLike]) -> DataType:
        said = unit.strip().casefold()
        if said in _BYTES:
            return DataType.BYTES
        if not isinstance(self.expr, MetricExpr):
            return DataType.DECIMAL
        number = float(self.value) if isinstance(self.value, int | float | Decimal) else None
        found = DataType(suggest_type(self.expr, number, fields))
        if found is DataType.PERCENT:
            return found if said in ("", "%") else DataType.DECIMAL
        return DataType.INTEGER if isinstance(self.value, int) else found


class Workbench:
    def __init__(self, reader: SourceReader, permit: ViewPermit) -> None:
        self._reader = reader
        self._permit = permit

    async def run(self, who: Asker, place: Place, query: str) -> Found:
        if place.language is Language.SQL:
            return await self._reader.all(place, query, who, self._permit, limit=ROWS_SHOWN)
        started = time.monotonic()
        found = await self.series(who, place, PromExpr.parse(query, Rollup.MAX).promql)
        labels = labels_of(found)
        rows = [(*(s.labels.get(n) for n in labels), s.points[-1][1]) for s in found if s.points]
        return Found(
            columns=[*(Column(n, "text") for n in labels), Column("value", "number")],
            rows=rows[:ROWS_SHOWN],
            more=len(rows) > ROWS_SHOWN,
            ms=round((time.monotonic() - started) * 1000),
        )

    async def series(self, who: Asker, place: Place, promql: str) -> list[Series]:
        async def ask(session: PromSession, timeout_s: int) -> list[Series]:
            return await session.instant(promql, at=utcnow().timestamp(), timeout_s=timeout_s)

        return await self._reader.ask(place, who, ask)

    async def measure(
        self,
        who: Asker,
        place: Place,
        query: str,
        fields: Sequence[FieldLike],
        metrics: Sequence[MetricDraft],
    ) -> list[Measured]:
        parsed = [_parsed(place.language, m, fields) for m in metrics]
        good = {i: m.expr for i, m in enumerate(parsed) if m.expr is not None}
        if not good:
            return parsed
        if place.language is Language.PROMQL:
            read: _Read = _PromRead(self, who, place)
        else:
            read = _SqlRead(self, who, place, query)
        for i, found in (await _each_or_together(read, good)).items():
            parsed[i] = replace(found, expr=good[i]) if not found.error else found
        return parsed

    async def values(self, who: Asker, place: Place, query: str, exprs: Sequence[_Expr]) -> Found:
        w = self._reader.writer(place)
        inner = self._reader.inner(place, query)
        chosen = ", ".join(
            f"{metric_sql(e.ast, w)} AS {w.quote(f'm{i}')}"
            for i, e in enumerate(exprs)
            if isinstance(e, MetricExpr)
        )
        sql = f"SELECT {chosen}\nFROM (\n{inner}\n) AS d"
        return await self._reader.rows(place, sql, w.params, who, self._permit, limit=1)


type _Read = Callable[[Sequence[_Expr]], Awaitable[list[Measured]]]


class _SqlRead:
    def __init__(self, bench: Workbench, who: Asker, place: Place, query: str) -> None:
        self._bench, self._who, self._place, self._query = bench, who, place, query

    async def __call__(self, exprs: Sequence[_Expr]) -> list[Measured]:
        found = await self._bench.values(self._who, self._place, self._query, exprs)
        row = found.rows[0] if found.rows else (None,) * len(exprs)
        return [Measured(value) for value in row]


class _PromRead:
    def __init__(self, bench: Workbench, who: Asker, place: Place) -> None:
        self._bench, self._who, self._place = bench, who, place

    async def __call__(self, exprs: Sequence[_Expr]) -> list[Measured]:
        parts = [f"(\n{e.text()}\n)" for e in exprs]
        found = await self._bench.series(self._who, self._place, together(parts))
        by_metric: dict[str, list[Series]] = {}
        for one in found:
            by_metric.setdefault(one.labels.get(METRIC_TAG, "0"), []).append(one)
        return [_current(by_metric.get(str(i), [])) for i in range(len(exprs))]


def _current(series: Sequence[Series]) -> Measured:
    alone = series[0].points[-1][1] if len(series) == 1 and series[0].points else None
    return Measured(alone, len(series), tuple(labels_of(series)))


def _parsed(language: Language, m: MetricDraft, fields: Sequence[FieldLike]) -> Measured:
    try:
        if language is Language.PROMQL:
            return Measured(expr=PromExpr.parse(m.expr, m.rollup or Rollup.MAX))
        return Measured(expr=MetricExpr.parse(m.expr, fields))
    except ExprError as exc:
        return Measured(error=exc.message, pos=exc.pos)


async def _each_or_together(read: _Read, wanted: Mapping[int, _Expr]) -> dict[int, Measured]:
    try:
        return dict(zip(wanted, await read([*wanted.values()]), strict=True))
    except (DbError, SqlRefused) as exc:
        if isinstance(exc, DbError) and exc.kind not in WRONG_QUERY:
            raise
        if len(wanted) == 1:
            return {next(iter(wanted)): Measured(error=_said(exc))}
    out: dict[int, Measured] = {}
    # 逐个：合在一条里查不出来，才分开找是哪一个指标写错了
    for i, expr in wanted.items():
        out |= await _each_or_together(read, {i: expr})
    return out


def _said(exc: DbError | SqlRefused) -> str:
    wrong = isinstance(exc, DbError) and exc.kind is DbErrorKind.BAD_QUERY
    return t("promql.wrong", problem=exc.message) if wrong else exc.message
