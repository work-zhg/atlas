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
    status_code = 503
    default_code = "UNAVAILABLE"


class ModelUnavailable(Unavailable):
    public = True


CATALOG = ErrorCatalog(
    {
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "INVALID": (400, "填的内容不对，见 message"),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
    }
)
