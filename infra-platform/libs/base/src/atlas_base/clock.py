from __future__ import annotations

from datetime import UTC, datetime
from typing import overload

__all__ = ["iso", "utcnow"]


def utcnow() -> datetime:
    return datetime.now(UTC)


@overload
def iso(value: datetime) -> str: ...
@overload
def iso(value: None) -> None: ...
@overload
def iso(value: datetime | None) -> str | None: ...
def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
