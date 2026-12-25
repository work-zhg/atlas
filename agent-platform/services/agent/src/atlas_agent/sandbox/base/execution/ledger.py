from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_base import utcnow

if TYPE_CHECKING:
    from atlas_redis import RedisClient

__all__ = ["ActivityLedger"]

TTL_S = 7 * 24 * 3600


class ActivityLedger:
    def __init__(self, redis: RedisClient, *, prefix: str = "atlas:sandbox") -> None:
        self._r = redis
        self._prefix = prefix

    def _running(self, sandbox_uuid: UUID) -> str:
        return f"{self._prefix}:{sandbox_uuid}:running"

    def _active(self, sandbox_uuid: UUID) -> str:
        return f"{self._prefix}:{sandbox_uuid}:active"

    async def started(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        key = self._running(sandbox_uuid)
        await self._r.sadd(key, cmd_id)
        await self._r.expire(key, TTL_S)
        await self.touch(sandbox_uuid)

    async def still_running(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        key = self._running(sandbox_uuid)
        await self._r.sadd(key, cmd_id)
        await self._r.expire(key, TTL_S)

    async def finished(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        await self._r.srem(self._running(sandbox_uuid), cmd_id)
        await self.touch(sandbox_uuid)

    async def drop(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        await self._r.srem(self._running(sandbox_uuid), cmd_id)

    async def running(self, sandbox_uuid: UUID) -> set[str]:
        key = self._running(sandbox_uuid)
        members = await self._r.smembers(key)
        if members:
            await self._r.expire(key, TTL_S)
        return {m.decode() if isinstance(m, bytes) else str(m) for m in members}

    async def touch(self, sandbox_uuid: UUID) -> None:
        await self._r.set(self._active(sandbox_uuid), utcnow().timestamp(), ex=TTL_S)

    async def last_active(self, sandbox_uuid: UUID) -> datetime:
        key = self._active(sandbox_uuid)
        await self._r.set(key, utcnow().timestamp(), ex=TTL_S, nx=True)
        raw = await self._r.get(key)
        await self._r.expire(key, TTL_S)
        try:
            return datetime.fromtimestamp(float(raw), UTC)
        except (TypeError, ValueError):
            return utcnow()
