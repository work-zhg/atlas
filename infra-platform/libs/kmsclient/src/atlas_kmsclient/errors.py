"""客户端库对外只有一种错误：KmsError，按 kind 区分该怎么处理。"""

from __future__ import annotations

from enum import StrEnum

__all__ = ["KmsError", "KmsErrorKind"]


class KmsErrorKind(StrEnum):
    #: 连不上、超时、KMS 5xx：已经解过的机密继续用旧值，从没解过的这次失败
    UNAVAILABLE = "unavailable"
    #: 401 / 403：调用方没写在这把密钥上、少了这一项操作、密钥或版本停用了
    DENIED = "denied"
    #: 密文被改过、截断了、不是 KMS 的密文（对外不分原因）
    DECRYPT_FAILED = "decrypt_failed"
    #: 请求本身不对：明文超过 32 KB、编码格式不对
    INVALID = "invalid"


class KmsError(Exception):
    def __init__(
        self, kind: KmsErrorKind, message: str, *, code: str = "", status: int = 0
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        #: KMS 回的错误码（DENIED 时如 NOT_GRANTED、VERSION_UNUSABLE）；连不上时为空
        self.code = code
        self.status = status

    def __str__(self) -> str:
        return f"[{self.kind.value}{':' + self.code if self.code else ''}] {self.message}"
