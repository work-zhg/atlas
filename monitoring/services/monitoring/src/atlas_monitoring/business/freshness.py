from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Self

from .catalog import Catalog

__all__ = ["DataState", "Freshness", "oldest"]


@dataclass(frozen=True)
class Freshness:
    released: Mapping[str, tuple[date, str]]

    @classmethod
    def read(cls, rows: Iterable[tuple[Any, ...]]) -> Self:
        return cls({str(name): (day, str(at)) for name, day, at in rows if day is not None})

    def within(self, tables: Collection[str]) -> Freshness:
        return Freshness({n: found for n, found in self.released.items() if n in tables})

    @property
    def version(self) -> str:
        return ";".join(f"{name}={day}@{at}" for name, (day, at) in sorted(self.released.items()))

    def day(self, table: str) -> date | None:
        found = self.released.get(table)
        return found[0] if found else None

    def saved(self, before: Mapping[str, str] | None = None) -> dict[str, str]:
        now = {name: day.isoformat() for name, (day, _) in self.released.items()}
        return {name: max(day, (before or {}).get(name, day)) for name, day in now.items()}


def oldest(saved: Mapping[str, str], tables: Collection[str]) -> date | None:
    days = [date.fromisoformat(day) for name, day in saved.items() if name in tables]
    return min(days) if days else None


@dataclass(frozen=True)
class DataState:
    until: date | None
    late: date | None

    @classmethod
    def of(cls, saved: Mapping[str, str], catalog: Catalog, now: datetime) -> Self:
        until = oldest(saved, catalog.names)
        expected = catalog.expected(catalog.names, now)
        late = until is not None and expected is not None and until < expected
        return cls(until, expected if late else None)
