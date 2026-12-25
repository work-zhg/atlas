from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .client import RedisClient
from .middleware import FAIL_OPEN_FALLBACK
from .scripts import ScriptRegistry

__all__ = ["AtomicQuota", "QuotaResult", "SpendResult"]

_SCRIPT_WINDOW = "atlas_redis.quota.fixed_window"
_LUA_WINDOW = """
local c = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if c == 1 or ttl < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
  ttl = tonumber(ARGV[1])
end
return {c, ttl}
"""

_SCRIPT_SPEND = "atlas_redis.quota.add_spend"
_LUA_SPEND = """
if ARGV[3] == '1' and redis.call('EXISTS', KEYS[1]) == 0 then
  return false
end
local v = redis.call('INCRBYFLOAT', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], ARGV[2])
return v
"""


@dataclass(frozen=True, slots=True)
class QuotaResult:
    allowed: bool
    count: int
    limit: int
    retry_after_s: int = 0
    degraded: bool = False


@dataclass(frozen=True, slots=True)
class SpendResult:
    total: Decimal | None
    missing: bool = False


class AtomicQuota:
    def __init__(
        self,
        *,
        commands: RedisClient,
        scripts: ScriptRegistry,
        fail_open: bool = True,
    ) -> None:
        self._client = commands.with_policy(fail_open=fail_open)
        self._scripts = scripts
        self._scripts.register(_SCRIPT_WINDOW, _LUA_WINDOW)
        self._scripts.register(_SCRIPT_SPEND, _LUA_SPEND)

    async def allow(
        self,
        key: str,
        *,
        limit: int,
        window_s: int = 60,
        key_pattern: str = "quota:window",
    ) -> QuotaResult:
        if limit <= 0:
            return QuotaResult(allowed=True, count=0, limit=limit)
        res = await self._scripts.run(
            _SCRIPT_WINDOW,
            keys=(key,),
            args=(str(window_s),),
            client=self._client,
            key_pattern=key_pattern,
        )
        if res is FAIL_OPEN_FALLBACK:
            return QuotaResult(allowed=True, count=0, limit=limit, degraded=True)
        count = int(res[0])
        ttl = max(int(res[1]), 1)
        if count > limit:
            return QuotaResult(allowed=False, count=count, limit=limit, retry_after_s=ttl)
        return QuotaResult(allowed=True, count=count, limit=limit)

    async def add_spend(
        self,
        key: str,
        amount: Decimal,
        *,
        ttl_s: int = 40 * 86_400,
        key_pattern: str = "quota:spend",
        only_existing: bool = False,
    ) -> SpendResult:
        res = await self._scripts.run(
            _SCRIPT_SPEND,
            keys=(key,),
            args=(str(amount), str(ttl_s), "1" if only_existing else "0"),
            client=self._client,
            key_pattern=key_pattern,
        )
        if res is FAIL_OPEN_FALLBACK:
            return SpendResult(None)
        if res is None:
            return SpendResult(None, missing=True)
        return SpendResult(Decimal(res.decode() if isinstance(res, bytes) else str(res)))
