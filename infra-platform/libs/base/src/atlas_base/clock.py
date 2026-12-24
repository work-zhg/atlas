from __future__ import annotations

from datetime import UTC, datetime
from typing import overload

__all__ = ["iso", "utcnow"]


def utcnow() -> datetime:
    """当前时间，带时区的 UTC。★ 不用 datetime.utcnow()：它没有时区，和库里读出来的一比较就报错。"""
    return datetime.now(UTC)


@overload
def iso(value: datetime) -> str: ...
@overload
def iso(value: None) -> None: ...
@overload
def iso(value: datetime | None) -> str | None: ...
def iso(value: datetime | None) -> str | None:
    """时间写成接口里的字符串（ISO 8601，带时区）；没有时间就是空。"""
    return value.isoformat() if value is not None else None
