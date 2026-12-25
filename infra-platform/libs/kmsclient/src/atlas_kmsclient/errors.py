from __future__ import annotations

from enum import StrEnum

__all__ = ["KmsError", "KmsErrorKind"]


class KmsErrorKind(StrEnum):
    UNAVAILABLE = "unavailable"
    DENIED = "denied"
    DECRYPT_FAILED = "decrypt_failed"
    INVALID = "invalid"


class KmsError(Exception):
    def __init__(
        self, kind: KmsErrorKind, message: str, *, code: str = "", status: int = 0
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.code = code
        self.status = status

    def __str__(self) -> str:
        return f"[{self.kind.value}{':' + self.code if self.code else ''}] {self.message}"
