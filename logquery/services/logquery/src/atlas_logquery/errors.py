from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG", "Invalid", "LogQueryError", "Unavailable"]


class LogQueryError(AppError):
    pass


class Invalid(LogQueryError):
    status_code = 422


class Unavailable(LogQueryError):
    status_code = 503
    public = True


CATALOG = ErrorCatalog(
    {
        "LOGS_REFUSED": (422, "日志库不接受这次查询，多半是超时：缩短时间范围再试"),
        "LOGS_UNREACHABLE": (503, "日志库连不上"),
        "TIME_RANGE": (422, "时间范围不对，或者太长"),
    }
)
