from __future__ import annotations

from typing import Any

__all__ = ["SYSTEM_BUSY", "AppError"]

SYSTEM_BUSY = "系统忙不过来了，请稍后再试"


class AppError(Exception):
    status_code: int = 400
    code: str = "INVALID"
    message: str = ""
    public: bool = False
    retry_after_s: int = 0

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details
