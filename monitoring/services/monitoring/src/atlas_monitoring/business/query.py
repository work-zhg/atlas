from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .catalog import Breakdown, Table

__all__ = [
    "FRESHNESS",
    "READ_MAX",
    "Slice",
    "Statement",
    "choices",
    "daily",
    "month_start",
    "named",
    "previous_month_start",
    "totals",
    "window_start",
]

READ_MAX = 2000
RECENT_DAYS = 30
CHOICES_MAX = 50

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")


@dataclass(frozen=True)
class Statement:
    sql: str
    params: tuple[object, ...] = ()
    limit: int = READ_MAX + 1


@dataclass(frozen=True)
class Slice:
    table: Table
    group: Breakdown | None = None
    within: Breakdown | None = None
    only: tuple[str, ...] = ()

    @property
    def key(self) -> tuple[str, str, str, tuple[str, ...]]:
        group, within = self.group, self.within
        return (
            self.table.table,
            group.key if group else "",
            within.key if within else "",
            self.only,
        )


FRESHNESS = Statement("SELECT `table_name`, `biz_date`, `released_at` FROM `data_freshness`")


def month_start(day: date) -> date:
    return day.replace(day=1)


def previous_month_start(day: date) -> date:
    return month_start(month_start(day) - timedelta(days=1))


def window_start(day: date) -> date:
    return min(previous_month_start(day), day - timedelta(days=RECENT_DAYS - 1))


def _name(identifier: str) -> str:
    if not _IDENT.match(identifier):
        raise ValueError(f"不是合法的标识符：{identifier!r}")
    return f"`{identifier}`"


def _latest_name(table: Table, dimension: Breakdown) -> str:
    stamped = f"CONCAT(CAST({_name(table.date)} AS CHAR(10)), {_name(dimension.name)})"
    return f"SUBSTR(MAX({stamped}), 11)"


def _where(piece: Slice, start: date, end: date) -> tuple[str, tuple[object, ...]]:
    sql = f"{_name(piece.table.date)} BETWEEN %s AND %s"
    params: tuple[object, ...] = (start.isoformat(), end.isoformat())
    if piece.within is not None:
        marks = ", ".join(["%s"] * len(piece.only))
        sql += f" AND {_name(piece.within.id)} IN ({marks})"
        params += piece.only
    return sql, params


def totals(piece: Slice, columns: Sequence[str], day: date) -> Statement:
    when = _name(piece.table.date)
    picks: list[str] = []
    params: list[object] = []
    if piece.group is not None:
        picks += [_name(piece.group.id), _latest_name(piece.table, piece.group)]
    for column in columns:
        for sign, since in (("=", day), (">=", month_start(day))):
            picks.append(f"SUM(CASE WHEN {when} {sign} %s THEN {_name(column)} ELSE 0 END)")
            params.append(since.isoformat())
    where, bound = _where(piece, window_start(day), day)
    sql = f"SELECT {', '.join(picks)} FROM {_name(piece.table.table)} WHERE {where}"
    if piece.group is not None:
        sql += f" GROUP BY {_name(piece.group.id)} ORDER BY {_name(piece.group.id)}"
    return Statement(f"{sql} LIMIT {READ_MAX + 1}", (*params, *bound))


def daily(piece: Slice, columns: Sequence[str], day: date, only: str | None) -> Statement:
    when = _name(piece.table.date)
    where, params = _where(piece, window_start(day), day)
    if piece.group is not None and only is not None:
        where += f" AND {_name(piece.group.id)} = %s"
        params += (only,)
    sums = ", ".join(f"SUM({_name(c)})" for c in columns)
    return Statement(
        f"SELECT {when}, {sums} FROM {_name(piece.table.table)} WHERE {where} "
        f"GROUP BY {when} ORDER BY {when}",
        params,
    )


def named(table: Table, dimension: Breakdown, day: date, names: Sequence[str]) -> Statement:
    key, name = _name(dimension.id), _latest_name(table, dimension)
    where, params = _where(Slice(table), window_start(day), day)
    marks = ", ".join(["LOWER(%s)"] * len(names))
    where += f" AND (LOWER({_name(dimension.name)}) IN ({marks}) OR LOWER({key}) IN ({marks}))"
    return Statement(
        f"SELECT {key}, {name} FROM {_name(table.table)} WHERE {where} "
        f"GROUP BY {key} ORDER BY 2, 1 LIMIT {READ_MAX}",
        (*params, *names, *names),
    )


def choices(table: Table, dimension: Breakdown, day: date, search: str) -> Statement:
    key, name = _name(dimension.id), _latest_name(table, dimension)
    where, params = _where(Slice(table), window_start(day), day)
    if search:
        where += f" AND LOCATE(LOWER(%s), LOWER({_name(dimension.name)})) > 0"
        params += (search,)
    return Statement(
        f"SELECT {key}, {name} FROM {_name(table.table)} WHERE {where} "
        f"GROUP BY {key} ORDER BY 2, 1 LIMIT {CHOICES_MAX}",
        params,
    )
