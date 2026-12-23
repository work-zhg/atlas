"""错误。接口统一翻译为 `{code, message, details}`（和其他服务同一种格式）。

★ 任务跑失败不是这里的错误：那是一次运行的结果（runs/model.py 的 FailureKind），记进运行表。
"""

from __future__ import annotations

from typing import Any

__all__ = ["Conflict", "Invalid", "NotFound", "PlatformError", "Unavailable"]


class PlatformError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class Invalid(PlatformError):
    status_code = 422


class NotFound(PlatformError):
    status_code = 404


class Conflict(PlatformError):
    status_code = 409


class Unavailable(PlatformError):
    """依赖不可用：分析库、KMS、报表平台连不上。可以重做。"""

    status_code = 503
