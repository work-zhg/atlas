"""LogSearch：按编号查时间正序（看它一路经过了谁），其余查最新的在前。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from atlas_base import utcnow

from ..errors import Invalid
from ..settings import LogQuerySettings
from .logsql import Level, LogFilter, to_logsql
from .store import LogStore

__all__ = ["LogLine", "LogSearch", "SearchResult", "Slot"]

#: 柱状图大约分成几段
SLOTS = 60
#: 日志库自己加的，不给人看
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
    #: 其余字段，原样
    fields: dict[str, str]


@dataclass(frozen=True)
class SearchResult:
    lines: list[LogLine]
    #: 还有更多没给：到了行数上限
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
        # 多要一行：看得出是正好这么多，还是后面还有
        rows = await self._store.query(f"{to_logsql(f)} | sort by ({order}) limit {limit + 1}")
        return SearchResult([_line(r) for r in rows[:limit]], len(rows) > limit)

    async def volume(self, f: LogFilter) -> list[Slot]:
        """每一段时间各级别有多少行。级别的筛选不算在内：图上本来就按级别分色。"""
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
        """最近一天有日志的服务。"""
        now = self._clock()
        return await self._store.values(
            to_logsql(LogFilter(now - timedelta(days=1), now)), "service"
        )

    def _checked(self, f: LogFilter) -> LogFilter:
        if f.start.tzinfo is None or f.end.tzinfo is None:
            raise Invalid("TIME_RANGE", "时间要带时区")
        if f.start >= f.end:
            raise Invalid("TIME_RANGE", "开始时间要早于结束时间")
        hours = self._settings.query_max_hours
        if f.end - f.start > timedelta(hours=hours):
            raise Invalid("TIME_RANGE", f"一次最多查 {hours} 小时，请缩短时间范围")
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
