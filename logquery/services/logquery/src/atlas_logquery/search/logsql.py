"""页面上的条件 → LogsQL（VictoriaLogs 的查询语言）。

★ 只拼固定的几种条件，人填的内容一律当成带引号的字符串：贴进来的文字里有 | 、括号，也不会变成
  查询语句的一部分。
★ 编号整个相等才算：编号查到的是这一次请求经过的每个服务；它引起的后台任务带着 caused_by，
  也一起查出来。
"""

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


#: 日志里的级别是 Python 的叫法（atlas_servicekit/logs.py）；网关、数据库的另有写法
_LEVELS: dict[Level, tuple[str, ...]] = {
    Level.ERROR: ("ERROR", "CRITICAL", "error", "FATAL"),
    Level.WARNING: ("WARNING", "warn", "WARN"),
    Level.INFO: ("INFO", "info", "LOG"),
}


@dataclass(frozen=True)
class LogFilter:
    start: datetime
    end: datetime
    #: 请求编号；给了就只按它查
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
        # ★ 两边的 * 是「包含这一段」。不写就按词找：中文没有空格，一整句算一个词，搜「停机」
        #   找不到「开始停机」
        value = f"*{_quoted(f.text)}*"
        # 报错的堆栈在 exc 里，说明里常常只有一句「出错了」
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
