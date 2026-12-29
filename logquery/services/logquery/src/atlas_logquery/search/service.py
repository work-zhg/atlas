from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from atlas_base import utcnow

from ..errors import Invalid
from ..i18n import t
from ..settings import LogQuerySettings
from .logsql import Level, LogFilter, to_logsql
from .store import LogStore

__all__ = ["LogLine", "LogSearch", "SearchResult", "Slot"]

SLOTS = 60
_INNER = frozenset({"_time", "_msg", "_stream", "_stream_id"})
_LEVEL_OF = {
    "error": Level.ERROR,
    "critical": Level.ERROR,
    "fatal": Level.ERROR,
    "warning": Level.WARNING,
    "warn": Level.WARNING,
}


@dataclass(frozen=True)
class LogLine:
    at: str
    level: Level
    service: str
    message: str
    fields: dict[str, str]


@dataclass(frozen=True)
class SearchResult:
    lines: list[LogLine]
    truncated: bool


@dataclass(frozen=True)
class Slot:
    at: str
    counts: dict[Level, int]


class LogSearch:
    def __init__(
        self,
        store: LogStore,
        settings: LogQuerySettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._store = store
        self._settings = settings
        self._clock = clock

    async def search(self, f: LogFilter) -> SearchResult:
        f = self._checked(f)
        limit = self._settings.query_max_rows
        order = "_time" if f.request_id else "_time desc"
        rows = await self._store.query(f"{to_logsql(f)} | sort by ({order}) limit {limit + 1}")
        return SearchResult([_line(r) for r in rows[:limit]], len(rows) > limit)

    async def volume(self, f: LogFilter) -> list[Slot]:
        f = replace(self._checked(f), level=None)
        step = max(1, round((f.end - f.start).total_seconds() / SLOTS))
        series = await self._store.hits(
            to_logsql(f), start=f.start.isoformat(), end=f.end.isoformat(), step=f"{step}s"
        )
        slots: dict[str, dict[Level, int]] = {}
        for one in series:
            level = _level(one["fields"].get("level", ""))
            for at, count in zip(one["timestamps"], one["values"], strict=True):
                counts = slots.setdefault(at, dict.fromkeys(Level, 0))
                counts[level] += int(count)
        return [Slot(at, slots[at]) for at in sorted(slots)]

    async def services(self) -> list[str]:
        now = self._clock()
        return await self._store.values(
            to_logsql(LogFilter(now - timedelta(days=1), now)), "service"
        )

    def _checked(self, f: LogFilter) -> LogFilter:
        if f.start.tzinfo is None or f.end.tzinfo is None:
            raise Invalid("TIME_RANGE", t("time.noTimezone"))
        if f.start >= f.end:
            raise Invalid("TIME_RANGE", t("time.order"))
        hours = self._settings.query_max_hours
        if f.end - f.start > timedelta(hours=hours):
            raise Invalid("TIME_RANGE", t("time.tooLong", count=hours))
        return f


def _level(word: str) -> Level:
    return _LEVEL_OF.get(word.lower(), Level.INFO)


def _line(row: Mapping[str, str]) -> LogLine:
    return LogLine(
        at=row.get("_time", ""),
        level=_level(row.get("level", "")),
        service=row.get("service", ""),
        message=row.get("_msg", ""),
        fields={
            k: v
            for k, v in sorted(row.items())
            if v and k not in _INNER and k not in ("level", "service")
        },
    )
