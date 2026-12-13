"""QuerySlots：每个分析库的同时查询槽位（c4-model/report/code-connections.html）。

    atlas:report:t:{企业}:slot:{连接}   有序集合：成员 = 这次查询，分数 = 开始时间（毫秒）

★ 全集群一份：报表服务多副本，各数各的会把「每个库最多 8 个」放大成 8 × 副本数。
★ 槽位带租约（超时 + 余量）：进程崩了、查询没走到结束，过一会儿也会自己放出来。
★ 占不到时等几秒（系统参数 query.slot_wait_s），还占不到就是 Busy：不在服务端长时间挂着请求，
  浏览器显示「排队中」、稍后重发。
★ Redis 不可用时放行（同平台其他限流的 Fail-Open）：保护不该因为 Redis 抖动挡住取数。
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_redis import FAIL_OPEN_FALLBACK, KeySpace, RedisClient, ScriptRegistry

__all__ = ["Busy", "QuerySlots", "Slot"]

logger = logging.getLogger(__name__)

_SCRIPT = "report.slots.acquire"
_LUA = """
local limit = tonumber(ARGV[1])
local now = tonumber(ARGV[2])
local lease = tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - lease)
if redis.call('ZCARD', KEYS[1]) >= limit then
  return 0
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], lease)
return 1
"""


class Busy(Exception):
    """这个分析库同时在查的数量满了。"""


@dataclass(frozen=True)
class Slot:
    key: str
    member: str


class QuerySlots:
    def __init__(self, redis: RedisClient | None, *, service: str) -> None:
        self._redis = redis
        self._keys = KeySpace(service, "slot")
        self._scripts: ScriptRegistry | None = None
        if redis is not None:
            self._scripts = ScriptRegistry(redis)
            self._scripts.register(_SCRIPT, _LUA)
            self._client = redis.with_policy(fail_open=True)

    async def acquire(
        self, tenant: UUID, conn_uuid: UUID, limit: int, *, wait_s: float, lease_s: float
    ) -> Slot | None:
        """占一个槽位；等 wait_s 还占不到抛 Busy。Redis 不可用时放行（返回 None）。"""
        if self._redis is None or self._scripts is None:
            return None
        key = self._keys.key(conn_uuid, tenant=tenant)
        member = uuid.uuid4().hex
        deadline = time.monotonic() + max(0.0, wait_s)
        delay = 0.1
        while True:
            try:
                res: Any = await self._scripts.run(
                    _SCRIPT,
                    keys=(key,),
                    args=(
                        str(limit),
                        str(int(time.time() * 1000)),
                        member,
                        str(int(lease_s * 1000)),
                    ),
                    client=self._client,
                    key_pattern=self._keys.pattern("*", has_tenant=True),
                )
            except Exception:
                logger.warning("Redis 不可用，这次不限分析库的同时查询数", exc_info=True)
                return None
            if res is FAIL_OPEN_FALLBACK:
                return None
            if int(res) == 1:
                return Slot(key, member)
            if time.monotonic() >= deadline:
                raise Busy()
            await asyncio.sleep(delay)
            delay = min(delay * 1.5, 0.5)

    async def release(self, slot: Slot | None) -> None:
        if slot is None or self._redis is None:
            return
        try:
            await self._client.execute(
                "ZREM",
                slot.key,
                slot.member,
                keys=(slot.key,),
                key_pattern=self._keys.pattern("*", has_tenant=True),
            )
        except Exception:
            logger.warning("还槽位失败（过一会儿自己过期）", exc_info=True)
