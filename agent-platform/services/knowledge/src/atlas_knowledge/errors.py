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
    "KnowledgeError",
    "ModelUnavailable",
    "NotFound",
    "Unavailable",
]


class KnowledgeError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""

    default_code = "INVALID"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(self.default_code, message, **details)


class Invalid(KnowledgeError):
    status_code = 400


class Forbidden(KnowledgeError):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFound(KnowledgeError):
    status_code = 404
    default_code = "NOT_FOUND"


class Conflict(KnowledgeError):
    status_code = 409
    default_code = "CONFLICT"


class Unavailable(KnowledgeError):
    """依赖的服务（用户中心）暂不可用。"""

    status_code = 503
    default_code = "UNAVAILABLE"


class ModelUnavailable(Unavailable):
    """远程向量 / 重排模型暂时不可用（重试后仍失败，或熔断中）。

    ★ 说清楚是哪个模型：换个向量模型就能用，是知识库的管理员能处理的。
    """

    public = True


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "INVALID": (400, "填的内容不对，见 message"),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
    }
)
