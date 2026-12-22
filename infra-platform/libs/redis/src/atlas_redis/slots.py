"""全部副本共用的并发名额（c4-model/infra-platform/code-redis.html · SharedSlots）。

    slots = SharedSlots(client, KeySpace("report", "slot"))
    async with await slots.acquire(conn_uuid, limit=8, wait_s=5):
        ...                       # 做多久都行：名额自动续期，退出时还掉

    有序集合：成员 = 这次占用，分数 = 名额到期的时刻（毫秒）

用在「同时最多几个」要算上全部副本的地方。进程里的 asyncio.Semaphore 各数各的，几个副本加起来
就是上限的几倍。

★ 名额带租约：进程崩了、没走到归还，过一个租约（默认 30 秒）自己放出来。租约不是工作时长上限，
  占着期间每 1/3 个租约续一次。
★ 时刻一律取 Redis 的钟：各副本的钟有偏差，用自己的会提前收走别人的名额。
★ Redis 不可用时放行：上限是保护，不该因为 Redis 抖动挡住业务。
★ 占不到时轮询重试，不保证先来先得。
"""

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
#: 记下名额、到期时刻；整个键活得比最晚到期的名额久就行（一个键上的租约可以不一样长）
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
#: ★ 名额已经过期被收走也照样续上：活已经在做了，收回名额停不下它
_RENEW = "atlas_redis.slots.renew"
_LUA_RENEW = _NOW + _HOLD

_MIN_WAIT_S = 0.1
_MAX_WAIT_S = 0.5


class SlotsFull(Exception):
    """等到期限还占不到。"""


class Slot:
    """占着的一个名额。async with 期间自动续期，退出时还掉。"""

    def __init__(self, slots: SharedSlots, key: str, member: str | None, lease_s: float) -> None:
        self._slots = slots
        self._key = key
        #: None = Redis 不可用时放行的，没有真占着名额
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
                # ★ 等正在路上的那次续期回来再还，不打断它：晚到的续期会把还掉的名额又占回来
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
        """还掉名额。不用 async with 的调用方自己调；还过再调没有影响。"""
        member, self._member = self._member, None
        if member is not None:
            await self._slots._release(self._key, member)


class SharedSlots:
    def __init__(self, redis: RedisClient | None, keys: KeySpace) -> None:
        """redis 为空：没有配 Redis 的部署，不限。"""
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
        """占一个名额。parts、tenant：限的是什么（KeySpace.key）；limit：一共几个，0 = 不限。
        wait_s：占不到时最多等多久，还占不到抛 SlotsFull；math.inf 一直等。"""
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
                # 命令可能已经到了 Redis：别让没人要的名额占满一个租约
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
        """→ 占到没有；Redis 不可用返回 None。"""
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
