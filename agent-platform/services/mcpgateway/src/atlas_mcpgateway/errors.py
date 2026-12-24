"""领域错误。管理 / 内部接口统一翻译成 {"detail": 说明, "code": 错误码, "context": {...}}。

★ 数据面（/mcp/*）的拒绝不走这里：那里要按 MCP 协议回 JSON-RPC 错误体（invocation/rejection.py）。
"""

from __future__ import annotations

from typing import Any

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "GatewayError",
    "Invalid",
    "NotFound",
    "TooSoon",
    "Unauthorized",
    "Unavailable",
]


class GatewayError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""

    default_code = "INVALID"

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(code or self.default_code, message, **details)


class Invalid(GatewayError):
    status_code = 400
    default_code = "INVALID"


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
    """依赖的服务（用户中心、上游）暂不可用。判权查不到时一律拒绝，不放行（§5.8）。"""

    status_code = 503
    default_code = "UNAVAILABLE"


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "AUTHZ_UNAVAILABLE": (503, "用户中心暂时不可用，判不了权限"),
        "CLIENT_KEY_NOT_FOUND": (404, "这个客户端还没有 Key"),
        "CLIENT_TYPE_FORBIDDEN": (403, "调用方应用不能操作这个客户端类型"),
        "CLIENT_TYPE_UNKNOWN": (404, "没有登记的客户端类型"),
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "DISCOVERY_FAILED": (400, "连不上上游，或上游没有给出工具列表"),
        "INVALID": (400, "填的内容不对，见 message"),
        "KMS_REJECTED": (503, "密钥管理服务加不了密，或解不开凭据"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时连不上"),
        "SERVICE_EXISTS": (409, "已经有同名的 MCP 服务"),
        "TOO_SOON": (429, "刚做过，过一会儿再来"),
        "UC_REGISTERED": (409, "用户中心里已经登记过这条数据"),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
        "UPSTREAM_ADDRESS": (400, "上游地址不能用：解析不了，或是平台自己的网络"),
    }
)
