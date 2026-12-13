"""错误。接口统一翻译为 `{code, message, details}`（和用户中心、KMS 同一种格式）。

★ 取数取不到不是错误：取数接口回 200 和一个原因（query/model.py 的 QueryFailure），
  每张图各自说明，看板其他部分照常。这里的错误是请求本身不对或依赖不可用。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "ReportError",
    "Unauthorized",
    "Unavailable",
]


class ReportError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class Invalid(ReportError):
    status_code = 422


class Unauthorized(ReportError):
    status_code = 401


class Forbidden(ReportError):
    status_code = 403


class NotFound(ReportError):
    status_code = 404


class Conflict(ReportError):
    status_code = 409


class Unavailable(ReportError):
    """依赖不可用：用户中心、KMS 连不上。"""

    status_code = 503
