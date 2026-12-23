"""值对象 KeySecret：Key 原文是 mk- 加 32 字节随机数，页面只显示 mk-…末 4 位。

★ 库里只存摘要（认 Key 用）和末 4 位；智能体 Key 的原文另交 KMS 加密存（kms.py）。
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field

__all__ = ["KeySecret"]

_PREFIX = "mk-"


@dataclass(frozen=True)
class KeySecret:
    """★ repr 里没有原文：不会跟着日志、报错漏出去。"""

    text: str = field(repr=False)

    @classmethod
    def generate(cls) -> KeySecret:
        return cls(_PREFIX + secrets.token_urlsafe(32))

    @property
    def digest(self) -> str:
        """原文的 SHA-256 十六进制摘要（随机长串，不用慢哈希）。认 Key 只按它。"""
        return hashlib.sha256(self.text.encode()).hexdigest()

    @property
    def tail(self) -> str:
        return self.text[-4:]

    @staticmethod
    def mask(tail: str) -> str:
        """页面显示：mk-…末 4 位（库里只有末 4 位）。"""
        return f"{_PREFIX}…{tail}"
