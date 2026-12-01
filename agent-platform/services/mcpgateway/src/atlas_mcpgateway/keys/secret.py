"""值对象 KeySecret：Key 原文是 mk- 加 32 字节随机数，页面只显示 mk-…末 4 位。

★ 库里只存摘要（认 Key 用）和末 4 位；智能体 Key 的原文另交 KMS 加密存（kms.py）。
"""

from __future__ import annotations

import hashlib
import secrets

__all__ = ["PREFIX", "digest", "generate", "mask"]

PREFIX = "mk-"


def generate() -> str:
    return PREFIX + secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    """原文的 SHA-256 十六进制摘要（随机长串，不用慢哈希）。"""
    return hashlib.sha256(secret.encode()).hexdigest()


def mask(tail: str) -> str:
    return f"{PREFIX}…{tail}"
