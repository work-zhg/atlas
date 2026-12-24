"""领域错误。API 层统一翻译成 HTTP 状态码（api/app.py）。"""

from __future__ import annotations

from typing import Any

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "SkillError",
    "Unauthorized",
    "Unavailable",
]


class SkillError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""

    default_code = "INVALID"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(self.default_code, message, **details)


class Invalid(SkillError):
    status_code = 400


class Forbidden(SkillError):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFound(SkillError):
    status_code = 404
    default_code = "NOT_FOUND"


class Conflict(SkillError):
    """状态不允许这个操作（如审查一个已发布的版本）、或与现有数据冲突。"""

    status_code = 409
    default_code = "CONFLICT"


class Unauthorized(SkillError):
    """没登录、账号停用、不在这个租户里。"""

    status_code = 401
    default_code = "UNAUTHORIZED"


class Unavailable(SkillError):
    """依赖的服务（用户中心）暂时不可用：一律不放行。"""

    status_code = 503
    default_code = "UNAVAILABLE"


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "INVALID": (400, "填的内容不对，见 message"),
        "SCAN_BLOCKED": (400, "技能包没有通过检查；details.hits 是哪几处"),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
    }
)
