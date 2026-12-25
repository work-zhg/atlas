from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
import uuid
from types import TracebackType
from uuid import UUID

from .client import RedisClient
from .keyspace import KeySpace
from .middleware import FAIL_OPEN_FALLBACK
from .scripts import ScriptRegistry

__all__ = ["SharedSlots", "Slot", "SlotsFull"]

logger = logging.getLogger(__name__)

_NOW = "local t = redis.call('TIME') local now = t[1] * 1000 + math.floor(t[2] / 1000) "
_HOLD = (
    "redis.call('ZADD', KEYS[1], now + ARGV[2], ARGV[1]) "
    "if redis.call('PTTL', KEYS[1]) < tonumber(ARGV[2]) then "
    "  redis.call('PEXPIRE', KEYS[1], ARGV[2]) "
    "end return 1"
)
_ACQUIRE = "atlas_redis.slots.acquire"
_LUA_ACQUIRE = (
    _NOW + "redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now) "
    "if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return 0 end " + _HOLD
)
_RENEW = "atlas_redis.slots.renew"
_LUA_RENEW = _NOW + _HOLD

_MIN_WAIT_S = 0.1
_MAX_WAIT_S = 0.5


class SlotsFull(Exception):
    pass


class Slot:
    def __init__(self, slots: SharedSlots, key: str, member: str | None, lease_s: float) -> None:
        self._slots = slots
        self._key = key
        self._member = member
        self._lease_s = lease_s
        self._renewing: asyncio.Task[None] | None = None
        self._done = asyncio.Event()

    async def __aenter__(self) -> Slot:
        if self._member is not None:
            self._renewing = asyncio.create_task(self._renew(), name=f"slot-renew:{self._key}")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._done.set()
        try:
            if self._renewing is not None:
                await self._renewing
        finally:
            await self.release()

    async def _renew(self) -> None:
        assert self._member is not None
        while True:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self._lease_s / 3):
                    await self._done.wait()
                    return
            await self._slots._hold(_RENEW, self._key, self._member, self._lease_s)

    async def release(self) -> None:
        member, self._member = self._member, None
        if member is not None:
            await self._slots._release(self._key, member)


class SharedSlots:
    def __init__(self, redis: RedisClient | None, keys: KeySpace) -> None:
        self._keys = keys
        self._client = redis.with_policy(fail_open=True) if redis is not None else None
        if self._client is not None:
            self._scripts = ScriptRegistry(self._client)
            self._scripts.register(_ACQUIRE, _LUA_ACQUIRE)
            self._scripts.register(_RENEW, _LUA_RENEW)

    async def acquire(
        self,
        *parts: str | int | UUID,
        tenant: UUID | None = None,
        limit: int,
        wait_s: float = 0.0,
        lease_s: float = 30.0,
    ) -> Slot:
        key = self._keys.key(*parts, tenant=tenant)
        if limit <= 0 or self._client is None:
            return Slot(self, key, None, lease_s)
        member = uuid.uuid4().hex
        deadline = time.monotonic() + wait_s
        delay = _MIN_WAIT_S
        while True:
            try:
                got = await self._hold(_ACQUIRE, key, member, lease_s, limit)
            except asyncio.CancelledError:
                await self._release(key, member)
                raise
            if got is None:
                return Slot(self, key, None, lease_s)
            if got:
                return Slot(self, key, member, lease_s)
            left = deadline - time.monotonic()
            if left <= 0:
                raise SlotsFull()
            await asyncio.sleep(min(delay * random.uniform(0.7, 1.3), left))
            delay = min(delay * 1.5, _MAX_WAIT_S)

    async def _hold(
        self, script: str, key: str, member: str, lease_s: float, *args: int
    ) -> bool | None:
        try:
            res = await self._scripts.run(
                script,
                keys=(key,),
                args=(member, int(lease_s * 1000), *args),
                client=self._client,
                key_pattern=self._keys.pattern(),
            )
        except Exception:
            logger.warning("Redis 不可用，%s 这次不限并发", self._keys.domain, exc_info=True)
            return None
        return None if res is FAIL_OPEN_FALLBACK else bool(int(res))

    async def _release(self, key: str, member: str) -> None:
        assert self._client is not None
        try:
            await self._client.execute(
                "ZREM", key, member, keys=(key,), key_pattern=self._keys.pattern()
            )
        except Exception:
            logger.warning("还名额失败（过一个租约自己放出来）", exc_info=True)
