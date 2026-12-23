"""领域错误。API 层统一翻译为 `{code, message, details, request_id}`（和用户中心同一种格式）。"""

from __future__ import annotations

from atlas_base import AppError

__all__ = [
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "OpsError",
    "TooMany",
    "Unauthorized",
    "Upstream",
]


class OpsError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(OpsError):
    status_code = 422


class Unauthorized(OpsError):
    status_code = 401


class Forbidden(OpsError):
    status_code = 403


class NotFound(OpsError):
    status_code = 404


class Conflict(OpsError):
    status_code = 409


class TooMany(OpsError):
    """太频繁（自助注册的限频、每天封顶）。details 里带 retry_after（秒）。"""

    status_code = 429


class Upstream(OpsError):
    """业务系统调不通（连不上、超时、5xx）。

    ★ 原因照实说：看的人是运营人员，哪个系统坏了正是他要知道的。
    """

    status_code = 502
    public = True
