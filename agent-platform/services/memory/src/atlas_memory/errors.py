"""领域错误。怎么翻译成响应见 atlas_servicekit.errors；会回哪些错误码登记在最后的 CATALOG。

★ 客户端按 code 分支（例如目标主题已被拆分时按 details.catalog 重新选主题），不去匹配说明文字。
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
    "Invalid",
    "MemoryServiceError",
    "NotFound",
    "TopicGone",
    "Unauthorized",
    "Unavailable",
    "VersionMismatch",
]


class MemoryServiceError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""

    default_code = "INVALID"

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(code or self.default_code, message, **details)


class Invalid(MemoryServiceError):
    status_code = 400
    default_code = "INVALID"


class Unauthorized(MemoryServiceError):
    status_code = 401
    default_code = "UNAUTHORIZED"


class Forbidden(MemoryServiceError):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFound(MemoryServiceError):
    status_code = 404
    default_code = "NOT_FOUND"


class Conflict(MemoryServiceError):
    status_code = 409
    default_code = "CONFLICT"


class TopicGone(Conflict):
    """写入的目标主题已被拆分（或删除）：details 里带当前主题目录，客户端据此重新选择（§3.6）。"""

    default_code = "TOPIC_GONE"


class VersionMismatch(Conflict):
    """拆分提交时主题的版本号和客户端分组时看到的不一致：分组期间有新的写入（§3.6）。"""

    default_code = "VERSION_MISMATCH"


class Unavailable(MemoryServiceError):
    """依赖的服务（用户中心）暂不可用。打开数据权限开关的作用域此时一律拒绝（§3.7）。"""

    status_code = 503
    default_code = "UNAVAILABLE"


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ALREADY_UNDONE": (409, "这次写入已经撤销过了"),
        "BAD_KEY": (400, "实例的关联主键写得不对"),
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "ENTRY_ACTIVE": (409, "条目本来就是有效的，不用恢复"),
        "ENTRY_NOT_ACTIVE": (409, "条目已删除，不能移动"),
        "ENTRY_NOT_FOUND": (404, "条目不存在"),
        "IDEMPOTENCY_GONE": (409, "这个幂等键对应的写入已被彻底删除"),
        "INVALID": (400, "填的内容不对，见 message"),
        "NOT_REGISTERED": (403, "实例还没有登记归属，不能访问"),
        "NO_PERMISSION": (403, "没有访问该实例的权限"),
        "REVISION_NOT_FOUND": (404, "修订不存在"),
        "SCOPE_EXISTS": (409, "作用域已存在"),
        "SCOPE_NOT_FOUND": (404, "作用域不存在"),
        "SPLIT_COVERAGE": (400, "分组没有正好覆盖原主题的全部有效条目"),
        "TOPIC_EXISTS": (409, "主题已存在"),
        "TOPIC_GONE": (409, "主题已被拆分或删除；details 里是现在的主题目录"),
        "TOPIC_NOT_FOUND": (404, "主题不存在"),
        "TOPIC_REQUIRED": (
            409,
            "原来的主题没了，要指定恢复到哪个；details.catalog 是现有的",
        ),
        "UNAVAILABLE": (503, "依赖的服务暂时不可用"),
        "UNDO_STALE": (409, "这次写入之后又有新的改动，不能直接撤销；details.entries 是哪几条"),
        "VERSION_MISMATCH": (409, "分组期间主题有新的写入，要重新分组"),
    }
)
