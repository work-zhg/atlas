from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from .catalog import Metric
from .definition import Picked, RuleDef, Span
from .query import RECENT_DAYS, Slice, month_start, previous_month_start

__all__ = [
    "Point",
    "Reading",
    "Series",
    "Total",
    "picked",
    "read_days",
    "read_totals",
    "readings",
    "trace",
]

type Sums = Mapping[str, Decimal]


@dataclass(frozen=True)
class Total:
    key: str
    name: str
    day: Sums = field(default_factory=dict)
    month: Sums = field(default_factory=dict)

    def value(self, metric: Metric, span: Span) -> float | None:
        return metric.measure(self.day if span is Span.DAY else self.month)


@dataclass(frozen=True)
class Reading:
    key: str
    name: str
    value: float | None


@dataclass(frozen=True)
class Point:
    day: date
    value: float | None


@dataclass(frozen=True)
class Series:
    current: list[Point]
    previous: list[Point]


def _number(value: Any) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal(0)


def read_totals(
    piece: Slice, columns: Sequence[str], rows: Iterable[tuple[Any, ...]]
) -> list[Total]:
    skip = 2 if piece.group is not None else 0
    found = []
    for row in rows:
        key, name = (str(row[0]), str(row[1] or row[0])) if skip else ("", "")
        sums = [_number(v) for v in row[skip:]]
        found.append(
            Total(
                key,
                name,
                day=dict(zip(columns, sums[::2], strict=True)),
                month=dict(zip(columns, sums[1::2], strict=True)),
            )
        )
    return found or ([] if skip else [Total("", "")])


def readings(
    d: RuleDef, metric: Metric, totals: Sequence[Total], known: Mapping[str, str] | None = None
) -> list[Reading]:
    names = {t.key: t.name for t in totals}
    absent = dict(known or {})
    if d.group and d.group == d.within:
        absent |= {p.key: p.name or p.key for p in d.only}
    empty = [Total(k, name) for k, name in absent.items() if k not in names]
    return [Reading(t.key, t.name, t.value(metric, d.span)) for t in (*totals, *empty)]


def read_days(columns: Sequence[str], rows: Iterable[tuple[Any, ...]]) -> dict[date, Sums]:
    return {_day(r[0]): dict(zip(columns, map(_number, r[1:]), strict=True)) for r in rows}


def _day(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _span(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _running(metric: Metric, days: Mapping[date, Sums], over: Sequence[date]) -> list[Point]:
    total: dict[str, Decimal] = {}
    points = []
    for day in over:
        for column, value in days.get(day, {}).items():
            total[column] = total.get(column, Decimal(0)) + value
        points.append(Point(day, metric.measure(total)))
    return points


def trace(metric: Metric, span: Span, days: Mapping[date, Sums], day: date) -> Series:
    if span is Span.DAY:
        recent = _span(day - timedelta(days=RECENT_DAYS - 1), day)
        return Series([Point(d, metric.measure(days.get(d, {}))) for d in recent], [])
    this, last = month_start(day), previous_month_start(day)
    return Series(
        _running(metric, days, _span(this, day)),
        _running(metric, days, _span(last, this - timedelta(days=1))),
    )


def picked(names: Sequence[Picked]) -> tuple[str, ...]:
    return tuple(sorted({p.key for p in names}))
