"""领域错误。API 层统一翻译为 `{code, message, details, request_id}`。"""

from __future__ import annotations

from atlas_base import AppError

__all__ = ["Conflict", "Forbidden", "Invalid", "NotFound", "TFError", "Unauthorized", "Upstream"]


class TFError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(TFError):
    status_code = 422


class Unauthorized(TFError):
    status_code = 401


class Forbidden(TFError):
    status_code = 403


class NotFound(TFError):
    status_code = 404


class Conflict(TFError):
    status_code = 409


class Upstream(TFError):
    """用户中心 / Atlas 不可用或返回意外结果。"""

    status_code = 502
