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
        "LOGS_REFUSED": (422, "查询执行失败或超时，请缩小时间范围"),
        "LOGS_UNREACHABLE": (503, "日志库连接失败"),
        "TIME_RANGE": (422, "时间范围错误或超过上限"),
    }
)
