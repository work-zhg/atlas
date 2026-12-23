"""领域错误。API 层统一翻译为 `{code, message, details, request_id}`（总体设计 §10）。"""

from __future__ import annotations

from atlas_base import AppError

__all__ = ["Conflict", "Forbidden", "Invalid", "NotFound", "UCError", "Unauthorized"]


class UCError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(UCError):
    status_code = 422


class Unauthorized(UCError):
    status_code = 401


class Forbidden(UCError):
    status_code = 403


class NotFound(UCError):
    status_code = 404


class Conflict(UCError):
    status_code = 409
