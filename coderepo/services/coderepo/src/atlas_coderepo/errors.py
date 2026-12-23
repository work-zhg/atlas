"""错误。接口统一翻译为 `{code, message, details, request_id}`（和用户中心、KMS 同一种格式）。

实例那边的失败（适配器抛出）：
    INSTANCE_UNAUTHORIZED   令牌失效、权限不够（401、403）：实例标成「令牌失效」，不重试（503）
    INSTANCE_UNREACHABLE    连不上、超时、5xx（503）
    INSTANCE_NOT_WRITABLE   实例连接失败时的写操作直接拒（409）
    NOT_SUPPORTED           这类实例做不到（GitHub 不能建账号、不能代管公钥……）（409）
"""

from __future__ import annotations

from typing import Any

from atlas_base import AppError

__all__ = [
    "CodeRepoError",
    "Conflict",
    "Forbidden",
    "InstanceFailed",
    "Invalid",
    "NotFound",
    "NotSupported",
    "Unauthorized",
    "Unavailable",
]


class CodeRepoError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(CodeRepoError):
    status_code = 422


class Unauthorized(CodeRepoError):
    status_code = 401


class Forbidden(CodeRepoError):
    status_code = 403


class NotFound(CodeRepoError):
    status_code = 404


class Conflict(CodeRepoError):
    status_code = 409


class NotSupported(Conflict):
    """这类实例做不到：如实说明，不假装统一。"""

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__("NOT_SUPPORTED", message, **details)


class Unavailable(CodeRepoError):
    """平台自己的依赖不可用：用户中心、KMS 连不上。用户处理不了，只说系统忙，原文进日志。"""

    status_code = 503


class InstanceFailed(Unavailable):
    """企业自己的代码托管实例出了问题：地址、令牌是企业管的，原因要告诉他。"""

    public = True
