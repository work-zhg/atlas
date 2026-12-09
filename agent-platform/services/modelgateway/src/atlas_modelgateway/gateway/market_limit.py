"""市场模型按企业限流（c4-model/modelgateway/code-gateway-admission.html · MarketLimiter）。

所有企业共用一份推理算力：每个企业每分钟最多几次、同时最多几个请求（默认值在市场模型上，运营人员
可以给单个企业调）。在预算之后、扣 Key 的 RPM 之前判：超了直接拒绝（429，不排队），也不扣 Key 的
RPM。

    分钟计数   modelgw:market:rpm:{租户}:{模型}:{分钟}
    并发格     modelgw:market:conc:{租户}:{模型}（有序集合：成员 = 这次调用，分数 = 开始时间）

★ 两个判断和计入在一条 Lua 里做完：超了的那一项、另一项都不计。
★ 并发格带过期时间（_LEASE_MS）：网关进程崩了、调用没走到结束，过一会儿也会自己释放。
★ 网关状态不可用时放行（同 QuotaGuard 的 Fail-Open）：限流是保护，不该因为 Redis 抖动挡住业务。
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_redis import FAIL_OPEN_FALLBACK, RedisClient, ScriptRegistry

from ..shared.kernel import ErrorCategory, GatewayError
from .config import ModelEntry

__all__ = ["Lease", "MarketLimiter"]

logger = logging.getLogger(__name__)

#: 并发格最长占多久（毫秒）：长流式回答也够用；崩了的调用最多占这么久
_LEASE_MS = 15 * 60 * 1000
_SCRIPT = "modelgw.market.acquire"
_LUA = """
local rpm_limit = tonumber(ARGV[1])
local conc_limit = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local ttl = tonumber(ARGV[5])
if conc_limit > 0 then
  redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now - ttl)
  if redis.call('ZCARD', KEYS[2]) >= conc_limit then
    return {0, 'concurrency'}
  end
end
if rpm_limit > 0 then
  local c = tonumber(redis.call('GET', KEYS[1]) or '0')
  if c >= rpm_limit then
    return {0, 'rpm'}
  end
  redis.call('INCR', KEYS[1])
  redis.call('EXPIRE', KEYS[1], 120)
end
if conc_limit > 0 then
  redis.call('ZADD', KEYS[2], now, ARGV[4])
  redis.call('PEXPIRE', KEYS[2], ttl)
end
return {1, 'ok'}
"""


@dataclass(frozen=True)
class Lease:
    """占着的一个并发格（没有并发上限时为空）。调用结束时 release。"""

    key: str
    member: str


class MarketLimiter:
    def __init__(self, redis: Any | None, *, prefix: str = "modelgw") -> None:
        self._redis = redis
        self._prefix = prefix
        self._scripts: ScriptRegistry | None = None
        if isinstance(redis, RedisClient):
            self._scripts = ScriptRegistry(redis)
            self._scripts.register(_SCRIPT, _LUA)
            self._client = redis.with_policy(fail_open=True)

    async def acquire(self, tenant: UUID, model: ModelEntry) -> Lease | None:
        """市场模型才判；超了抛 MODEL_BUSY（429）。

        → 占着的并发格（没有并发上限、不是市场模型为空）。
        """
        quota = model.market_quota
        if model.origin != "market" or quota is None or self._redis is None:
            return None
        rpm, conc = quota.rpm or 0, quota.concurrency or 0
        if rpm <= 0 and conc <= 0:
            return None
        minute = int(time.time() // 60)
        rpm_key = f"{self._prefix}:market:rpm:{tenant}:{model.name}:{minute}"
        conc_key = f"{self._prefix}:market:conc:{tenant}:{model.name}"
        member = uuid.uuid4().hex
        args = (str(rpm), str(conc), str(int(time.time() * 1000)), member, str(_LEASE_MS))
        try:
            if self._scripts is not None:
                res = await self._scripts.run(
                    _SCRIPT,
                    keys=(rpm_key, conc_key),
                    args=args,
                    client=self._client,
                    key_pattern="modelgw:market:*",
                )
                if res is FAIL_OPEN_FALLBACK:
                    return None
            else:
                res = await self._redis.eval(_LUA, 2, rpm_key, conc_key, *args)
        except Exception:
            logger.warning("网关状态不可用，这次不按企业限流市场模型", exc_info=True)
            return None
        ok = int(res[0])
        if not ok:
            which = res[1].decode() if isinstance(res[1], bytes) else str(res[1])
            if which == "rpm":
                wait = 60 - int(time.time()) % 60
                raise GatewayError(
                    ErrorCategory.MODEL_BUSY,
                    f"平台模型 {model.name} 繁忙：本企业每分钟最多 {rpm} 次，{wait} 秒后再试；"
                    "急用可以登记自己的模型",
                    retry_after_s=wait,
                )
            raise GatewayError(
                ErrorCategory.MODEL_BUSY,
                f"平台模型 {model.name} 繁忙：本企业同时最多 {conc} 个请求，稍后再试；"
                "急用可以登记自己的模型",
                retry_after_s=5,
            )
        return Lease(conc_key, member) if conc > 0 else None

    async def release(self, lease: Lease | None) -> None:
        if lease is None or self._redis is None:
            return
        try:
            if isinstance(self._redis, RedisClient):
                await self._client.execute(
                    "ZREM",
                    lease.key,
                    lease.member,
                    keys=(lease.key,),
                    key_pattern="modelgw:market:*",
                )
            else:
                await self._redis.zrem(lease.key, lease.member)
        except Exception:
            logger.warning("释放市场模型的并发格失败（过一会儿自己过期）", exc_info=True)
