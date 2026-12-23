"""错误。接口统一翻译为 `{code, message, details, request_id}`（和其他服务同一种格式）。

★ 任务跑失败不是这里的错误：那是一次运行的结果（runs/model.py 的 FailureKind），记进运行表。
"""

from __future__ import annotations

from atlas_base import AppError

__all__ = ["Conflict", "Invalid", "NotFound", "PlatformError", "Unavailable"]


class PlatformError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(PlatformError):
    status_code = 422


class NotFound(PlatformError):
    status_code = 404


class Conflict(PlatformError):
    status_code = 409


class Unavailable(PlatformError):
    """依赖不可用：分析库、KMS、报表平台连不上。可以重做。

    ★ 原因照实说：这些接口只给平台的运维人员用，哪一个连不上正是他要知道的。
    """

    status_code = 503
    public = True
