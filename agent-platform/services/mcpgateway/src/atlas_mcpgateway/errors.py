from __future__ import annotations

from dataclasses import asdict
from typing import Any

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

from .upstream.problems import AuthHint, ConnectProblem

__all__ = [
    "CATALOG",
    "Conflict",
    "ConnectFailed",
    "Forbidden",
    "GatewayError",
    "Invalid",
    "NotFound",
    "TooSoon",
    "Unauthorized",
    "Unavailable",
]


class GatewayError(AppError):
    default_code = "INVALID"

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(code or self.default_code, message, **details)


class Invalid(GatewayError):
    status_code = 400
    default_code = "INVALID"


class ConnectFailed(Invalid):
    default_code = "CONNECT_FAILED"

    def __init__(
        self, message: str, *, problem: ConnectProblem, hint: str, auth: AuthHint | None = None
    ) -> None:
        super().__init__(
            message, problem=problem.value, hint=hint, auth=asdict(auth) if auth else None
        )


class Unauthorized(GatewayError):
    status_code = 401
    default_code = "UNAUTHORIZED"


class Forbidden(GatewayError):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFound(GatewayError):
    status_code = 404
    default_code = "NOT_FOUND"


class Conflict(GatewayError):
    status_code = 409
    default_code = "CONFLICT"


class TooSoon(GatewayError):
    status_code = 429
    default_code = "TOO_SOON"


class Unavailable(GatewayError):
    status_code = 503
    default_code = "UNAVAILABLE"


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "AUTHZ_UNAVAILABLE": (503, "用户中心暂时不可用，判不了权限"),
        "CLIENT_KEY_NOT_FOUND": (404, "这个客户端还没有 Key"),
        "CLIENT_TYPE_FORBIDDEN": (403, "调用方应用不能操作这个客户端类型"),
        "CLIENT_TYPE_UNKNOWN": (404, "没有登记的客户端类型"),
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "CONNECT_FAILED": (400, "连不上要接入的服务；details.problem 是哪种原因，hint 是怎么处理"),
        "INVALID": (400, "填的内容不对，见 message"),
        "KMS_REJECTED": (503, "密钥管理服务加不了密，或解不开凭据"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时连不上"),
        "SERVICE_EXISTS": (409, "已经有同名的 MCP 服务"),
        "TOO_SOON": (429, "刚做过，过一会儿再来"),
        "UC_REGISTERED": (409, "用户中心里已经登记过这条数据"),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
    }
)
