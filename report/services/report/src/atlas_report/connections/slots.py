from __future__ import annotations

from uuid import UUID

from atlas_redis import RedisClient, SharedSlots, Slot, SlotsFull

from ..db.redis_keys import RedisKeys

__all__ = ["Busy", "QuerySlots"]


class Busy(Exception):
    pass


class QuerySlots:
    def __init__(self, redis: RedisClient | None, *, service: str) -> None:
        self._slots = SharedSlots(redis, RedisKeys(service).slots)

    async def acquire(self, tenant: UUID, conn_uuid: UUID, limit: int, *, wait_s: float) -> Slot:
        try:
            return await self._slots.acquire(conn_uuid, tenant=tenant, limit=limit, wait_s=wait_s)
        except SlotsFull as exc:
            raise Busy() from exc
