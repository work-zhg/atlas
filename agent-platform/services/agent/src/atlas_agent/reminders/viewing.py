from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow

__all__ = ["Viewing", "viewed_key"]


def viewed_key(thread_id: UUID, uid: UUID) -> str:
    return f"thread:viewed:{thread_id}:{uid}"


class Viewing:
    TTL_S = 2 * 86_400

    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def mark(self, thread_id: UUID, uid: UUID) -> None:
        await self._redis.set(viewed_key(thread_id, uid), str(utcnow().timestamp()), ex=self.TTL_S)

    async def last(self, thread_id: UUID, uid: UUID) -> datetime | None:
        at = await self._redis.get(viewed_key(thread_id, uid))
        return datetime.fromtimestamp(float(at), UTC) if at else None
