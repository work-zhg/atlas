from __future__ import annotations

from datetime import UTC, datetime

__all__ = ["utcnow"]


def utcnow() -> datetime:
    """当前时间，带时区的 UTC。★ 不用 datetime.utcnow()：它没有时区，和库里读出来的一比较就报错。"""
    return datetime.now(UTC)
