"""错误。接口统一翻译为 `{code, message, details}`（和用户中心、KMS 同一种格式）。

实例那边的失败（适配器抛出）：
    INSTANCE_UNAUTHORIZED   令牌失效、权限不够（401、403）：实例标成「令牌失效」，不重试（503）
    INSTANCE_UNREACHABLE    连不上、超时、5xx（503）
    INSTANCE_NOT_WRITABLE   实例连接失败时的写操作直接拒（409）
    NOT_SUPPORTED           这类实例做不到（GitHub 不能建账号、不能代管公钥……）（409）
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "CodeRepoError",
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "NotSupported",
    "Unauthorized",
    "Unavailable",
]


class CodeRepoError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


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
    """依赖不可用：用户中心、KMS、代码托管实例连不上。"""

    status_code = 503
