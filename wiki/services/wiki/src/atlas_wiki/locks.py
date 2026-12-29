from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from atlas_redis import KeySpace, RedisClient
from atlas_redislock import LockBusy, RedisLock
from atlas_tenancy import TenantScope

__all__ = ["Locks"]

_LOCK_S = 30.0


class Locks:
    def __init__(self, redis: RedisClient, keys: KeySpace) -> None:
        self._redis = redis
        self._keys = keys

    @asynccontextmanager
    async def hold(self, *parts: str | UUID, wait_s: float = 0.0) -> AsyncIterator[bool]:
        lock = RedisLock(
            self._redis.raw,
            self._keys.key(*parts, tenant=TenantScope.require()),
            ttl_s=_LOCK_S,
        )
        held = lock.hold(wait_s=wait_s)
        try:
            await held.__aenter__()
        except LockBusy:
            yield False
            return
        try:
            yield True
        except BaseException as exc:
            await held.__aexit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            await held.__aexit__(None, None, None)
