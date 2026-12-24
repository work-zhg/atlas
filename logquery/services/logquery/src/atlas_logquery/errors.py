"""错误。接口统一翻译为 `{code, message, details, request_id}`（和其他服务同一种格式）。"""

from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG", "Invalid", "LogQueryError", "Unavailable"]


class LogQueryError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(LogQueryError):
    status_code = 422


class Unavailable(LogQueryError):
    """日志库连不上。★ 原因照实说：只给平台的运维人员用。"""

    status_code = 503
    public = True


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "LOGS_REFUSED": (422, "日志库不接受这次查询，多半是超时：缩短时间范围再试"),
        "LOGS_UNREACHABLE": (503, "日志库连不上"),
        "TIME_RANGE": (422, "时间范围不对，或者太长"),
    }
)
