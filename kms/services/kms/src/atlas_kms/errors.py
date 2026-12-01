"""错误。接口统一翻译为 `{code, message, details}`（和用户中心、运营中心同一种格式）。

加解密的失败种类（c4-model/kms/code-crypto.html 的 CryptoFailure）对应这里的错误码：
    NOT_GRANTED        调用方不在这把密钥上 / 没有这一项操作 / 编码拼错（403，不区分，原因进审计）
    KEY_DISABLED       整把密钥停用了（403）
    VERSION_UNUSABLE   密文的版本已停用、待销毁、已销毁（403，details 里写状态）
    DECRYPT_FAILED     解不开：密文头或正文被改过、格式不对（400，不分原因，原因进审计）
    TOO_LARGE          明文超过 32 KB（413）
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "Conflict",
    "Forbidden",
    "Invalid",
    "KmsError",
    "NotFound",
    "TooLarge",
    "Unauthorized",
    "Unavailable",
]


class KmsError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class Invalid(KmsError):
    status_code = 422


class Unauthorized(KmsError):
    status_code = 401


class Forbidden(KmsError):
    status_code = 403


class NotFound(KmsError):
    status_code = 404


class Conflict(KmsError):
    status_code = 409


class TooLarge(KmsError):
    status_code = 413


class Unavailable(KmsError):
    """依赖不可用（用户中心连不上、审计写不进去）。"""

    status_code = 503
