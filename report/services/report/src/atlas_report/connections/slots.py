"""QuerySlots：每个分析库的同时查询名额（c4-model/report/code-connections.html）。

★ 全集群一份（atlas_redis.SharedSlots）：报表服务多副本，各数各的会把「每个库最多 8 个」放大成
  8 × 副本数。Redis 不可用时放行。
★ 占不到时等几秒（系统参数 query.slot_wait_s），还占不到就是 Busy：不在服务端长时间挂着请求，
  浏览器显示「排队中」、稍后重发。
"""

from __future__ import annotations

from uuid import UUID

from atlas_redis import RedisClient, SharedSlots, Slot, SlotsFull

from ..db.redis_keys import RedisKeys

__all__ = ["Busy", "QuerySlots"]


class Busy(Exception):
    """这个分析库同时在查的数量满了。"""


class QuerySlots:
    def __init__(self, redis: RedisClient | None, *, service: str) -> None:
        self._slots = SharedSlots(redis, RedisKeys(service).slots)

    async def acquire(self, tenant: UUID, conn_uuid: UUID, limit: int, *, wait_s: float) -> Slot:
        """占一个名额（async with 里用）；等 wait_s 还占不到抛 Busy。"""
        try:
            return await self._slots.acquire(conn_uuid, tenant=tenant, limit=limit, wait_s=wait_s)
        except SlotsFull as exc:
            raise Busy() from exc
