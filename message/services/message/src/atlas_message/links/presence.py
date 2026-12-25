from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_redis import KeySpace, RedisClient

__all__ = ["LinkPresence"]

TTL_S = 90


class LinkPresence:
    def __init__(self, redis: RedisClient, *, service: str) -> None:
        self._redis = redis
        self._keys = KeySpace(service, "link")

    async def mark(self, bot_uuid: UUID) -> None:
        await self._redis.set(self._keys.key(bot_uuid), "1", ex=TTL_S)

    async def connected(self, bot_uuids: Sequence[UUID]) -> set[UUID]:
        if not bot_uuids:
            return set()
        found = await self._redis.mget([self._keys.key(b) for b in bot_uuids])
        return {b for b, v in zip(bot_uuids, found, strict=True) if v is not None}
