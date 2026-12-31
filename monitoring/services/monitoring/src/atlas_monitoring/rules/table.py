from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from atlas_dataviews import Cell, DataView

from ..i18n import t
from .definition import Column, Problem, RuleDef
from .syntax import ColumnKind

__all__ = ["Row", "Table", "object_key", "object_name", "table_problems"]

type Row = dict[str, Cell]

RESERVED = frozenset(
    {"alertname", "origin", "rule", "hit", "builtin", "severity", "cause", "same_object"}
)
_ID, _NAME = "_uuid", "_name"


@dataclass(frozen=True)
class Table:
    columns: Sequence[Column]
    rows: Sequence[Row]
    more: bool = False
    ms: int = 0
    until: datetime | None = None
    sent: str = ""
    views: tuple[DataView, ...] = field(default=())
    used: frozenset[str] = frozenset()

    def titled(self, columns: Sequence[Column]) -> list[Column]:
        given = {c.name: c for c in columns}
        return [_renamed(c, was) if (was := given.get(c.name)) else c for c in self.columns]

    def fitted(self, d: RuleDef) -> RuleDef:
        columns = self.titled(d.columns)
        if not self.rows:
            held = {c.name for c in columns}
            columns += [c for c in d.columns if c.name not in held]
        return d.model_copy(update={"columns": columns})


def _renamed(found: Column, was: Column) -> Column:
    return found.model_copy(
        update={
            "title": was.title,
            "unit": was.unit,
            "titles": found.titles or was.titles,
            "units": found.units or was.units,
        }
    )


def _texts(columns: Sequence[Column]) -> list[str]:
    return [c.name for c in columns if c.kind is ColumnKind.TEXT]


def object_key(columns: Sequence[Column], row: Mapping[str, Cell]) -> str:
    names = _texts(columns)
    held = {*names}
    kept = sorted(
        n for n in names if not (n.endswith(_NAME) and n.removesuffix(_NAME) + _ID in held)
    )
    return "\x1f".join(f"{n}={row[n]}" for n in kept if row.get(n) not in (None, ""))


def object_name(columns: Sequence[Column], row: Mapping[str, Cell]) -> str:
    names = _texts(columns)
    held = {*names}
    shown = [n for n in names if not (n.endswith(_ID) and n.removesuffix(_ID) + _NAME in held)]
    return " · ".join(str(row[n]) for n in shown if row.get(n) not in (None, ""))


def table_problems(table: Table, most: int, *, promql: bool) -> Iterator[Problem]:
    if table.more or len(table.rows) > most:
        yield Problem("query", t("result.tooManyRows", count=most))
        return
    numbers = [c for c in table.columns if c.kind is ColumnKind.NUMBER]
    texts = _texts(table.columns)
    if not numbers and (table.columns or not promql):
        yield Problem("query", t("result.noNumber"))
    if len(table.rows) > 1 and not texts:
        yield Problem("query", t("result.noText"))
        return
    if promql and (taken := sorted(RESERVED & {*texts})):
        yield Problem("query", t("result.reservedLabel", names=taken))
    seen = Counter(object_key(table.columns, row) for row in table.rows)
    twice = next((r for r in table.rows if seen[object_key(table.columns, r)] > 1), None)
    if twice is not None:
        said = object_name(table.columns, twice)
        yield Problem(
            "query",
            t("result.repeatedPromql", name=said) if promql else t("result.repeated", name=said),
        )
