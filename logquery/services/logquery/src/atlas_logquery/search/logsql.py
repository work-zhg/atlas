from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

__all__ = ["Level", "LogFilter", "to_logsql"]


class Level(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


_LEVELS: dict[Level, tuple[str, ...]] = {
    Level.ERROR: ("ERROR", "CRITICAL", "error", "FATAL"),
    Level.WARNING: ("WARNING", "warn", "WARN"),
    Level.INFO: ("INFO", "info", "LOG"),
}


@dataclass(frozen=True)
class LogFilter:
    start: datetime
    end: datetime
    request_id: str = ""
    text: str = ""
    service: str = ""
    level: Level | None = None


def to_logsql(f: LogFilter) -> str:
    parts = [f"_time:[{_time(f.start)}, {_time(f.end)}]"]
    if f.request_id:
        value = _quoted(f.request_id)
        parts.append(f"(request_id:={value} or caused_by:={value})")
    if f.text:
        value = f"*{_quoted(f.text)}*"
        parts.append(f"(_msg:{value} or exc:{value})")
    if f.service:
        parts.append(f"service:={_quoted(f.service)}")
    if f.level is not None:
        parts.append(f"level:in({', '.join(_quoted(x) for x in _LEVELS[f.level])})")
    return " ".join(parts)


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
