from __future__ import annotations

import secrets
from uuid import UUID

from atlas_redis import KeySpace, RedisClient

__all__ = ["CODE_LENGTH", "VerifyCodes"]

CODE_LENGTH = 6


class VerifyCodes:
    def __init__(self, redis: RedisClient, *, service: str) -> None:
        self._redis = redis
        self._codes = KeySpace(service, "code")
        self._wrong = KeySpace(service, "wrong")

    async def issue(self, tenant: UUID, channel: str, uid: str, *, ttl_s: int) -> str:
        while True:
            code = f"{secrets.randbelow(10**CODE_LENGTH):0{CODE_LENGTH}d}"
            key = self._codes.key(channel, code, tenant=tenant)
            if await self._redis.set(key, uid, nx=True, ex=ttl_s):
                return code

    async def redeem(self, tenant: UUID, channel: str, code: str) -> str | None:
        found = await self._redis.getdel(self._codes.key(channel, code, tenant=tenant))
        if found is None:
            return None
        return found.decode() if isinstance(found, bytes) else str(found)

    async def blocked(self, tenant: UUID, account: UUID, *, max_wrong: int) -> bool:
        return int(await self._redis.get(self._wrong.key(account, tenant=tenant)) or 0) >= max_wrong

    async def wrong(self, tenant: UUID, account: UUID, *, ttl_s: int) -> None:
        key = self._wrong.key(account, tenant=tenant)
        await self._redis.incr(key)
        await self._redis.expire(key, ttl_s)
