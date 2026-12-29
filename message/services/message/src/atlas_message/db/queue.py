from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime
from sqlalchemy import Integer, String, Text, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, aliased, mapped_column

__all__ = ["BACKOFF_S", "Queued", "claim", "retry_at"]

BACKOFF_S = (10, 30, 120, 600, 3600)


class Queued:
    order_key: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")


def retry_at(attempts: int) -> datetime:
    return utcnow() + timedelta(seconds=BACKOFF_S[min(attempts, len(BACKOFF_S)) - 1])


async def claim(
    session: AsyncSession,
    model: Any,
    key: Callable[[Any], UUID],
    *,
    ready: str,
    unfinished: Collection[str],
    taken: str | None = None,
    lease_s: float,
    limit: int,
) -> list[tuple[UUID, UUID]]:
    earlier = aliased(model)
    now = utcnow()
    blocked = exists(
        select(earlier.id).where(
            earlier.order_key == model.order_key,
            earlier.status.in_(tuple(unfinished)),
            earlier.id < model.id,
        )
    )
    rows = list(
        await session.scalars(
            select(model)
            .where(model.status == ready, model.next_try_at <= now, ~blocked)
            .order_by(model.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        row.attempts += 1
        row.next_try_at = now + timedelta(seconds=lease_s)
        if taken is not None:
            row.status = taken
    await session.flush()
    return [(key(row), row.tenant_uuid) for row in rows]
