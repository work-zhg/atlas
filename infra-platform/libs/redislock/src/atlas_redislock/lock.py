from __future__ import annotations

import asyncio
import logging
import random
import time
from types import TracebackType
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

__all__ = ["LockBusy", "LockError", "LockLost", "RedisLock"]

_RENEW = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "  return redis.call('pexpire', KEYS[1], ARGV[2]) "
    "end return 0"
)
_RECLAIM = (
    "local v = redis.call('get', KEYS[1]) "
    "if v == false or v == ARGV[1] then "
    "  redis.call('set', KEYS[1], ARGV[1], 'PX', ARGV[2]) return 1 "
    "end return 0"
)
_RELEASE = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"
)

_MIN_BACKOFF_S = 0.05
_MAX_BACKOFF_S = 1.0


class LockError(Exception):
    def __init__(self, key: str, message: str) -> None:
        super().__init__(f"{message}：{key}")
        self.key = key


class LockBusy(LockError):
    def __init__(self, key: str) -> None:
        super().__init__(key, "锁被占用")


class LockLost(LockError):
    def __init__(self, key: str) -> None:
        super().__init__(key, "持有期间失去了锁")


class RedisLock:
    def __init__(
        self,
        redis: Any,
        key: str,
        *,
        ttl_s: float = 30.0,
        owner: str | None = None,
    ) -> None:
        if ttl_s <= 0:
            raise ValueError("ttl_s 必须大于 0")
        self._redis = redis
        self.key = key
        self.owner = owner or uuid4().hex
        self.ttl_s = ttl_s
        self._ttl_ms = max(int(ttl_s * 1000), 1)
        self._valid_until = 0.0

    async def acquire(self, *, wait_s: float = 0.0) -> bool:
        deadline = time.monotonic() + wait_s
        delay = _MIN_BACKOFF_S
        while True:
            sent = time.monotonic()
            if await self._redis.set(self.key, self.owner, nx=True, px=self._ttl_ms):
                self._valid_until = sent + self.ttl_s
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(delay * random.uniform(0.5, 1.5), remaining))
            delay = min(delay * 2, _MAX_BACKOFF_S)

    async def renew(self) -> bool:
        return await self._extend(_RENEW)

    async def reclaim(self) -> bool:
        return await self._extend(_RECLAIM)

    async def release(self) -> bool:
        self._valid_until = 0.0
        return bool(await self._eval(_RELEASE))

    async def owned(self) -> bool:
        value = await self._redis.get(self.key)
        if isinstance(value, bytes):
            value = value.decode()
        return value == self.owner

    def hold(self, *, wait_s: float = 0.0) -> _Hold:
        return _Hold(self, wait_s)

    async def _eval(self, script: str, *args: str) -> Any:
        return await self._redis.eval(script, 1, self.key, self.owner, *args)

    async def _extend(self, script: str) -> bool:
        sent = time.monotonic()
        ok = bool(await self._eval(script, str(self._ttl_ms)))
        self._valid_until = sent + self.ttl_s if ok else 0.0
        return ok


class _Hold:
    def __init__(self, lock: RedisLock, wait_s: float) -> None:
        self._lock = lock
        self._wait_s = wait_s
        self._task: asyncio.Task[Any] | None = None
        self._watchdog: asyncio.Task[None] | None = None
        self._cancelling = 0
        self._cancelled = False
        self._exiting = False

    async def __aenter__(self) -> RedisLock:
        task = asyncio.current_task()
        if task is None:
            raise RuntimeError("hold() 必须在 asyncio 任务里使用")
        if not await self._lock.acquire(wait_s=self._wait_s):
            raise LockBusy(self._lock.key)
        self._task = task
        self._cancelling = task.cancelling()
        self._watchdog = asyncio.create_task(
            self._watch(), name=f"redislock-watchdog:{self._lock.key}"
        )
        return self._lock

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._task is not None and self._watchdog is not None
        self._exiting = True
        self._watchdog.cancel()
        interrupted = False
        if self._cancelled:
            interrupted = (
                self._task.uncancel() <= self._cancelling
                and exc_type is not None
                and issubclass(exc_type, asyncio.CancelledError)
            )
        await asyncio.wait([self._watchdog])
        try:
            async with asyncio.timeout(self._lock.ttl_s):
                await self._lock.release()
        except Exception:
            logger.warning(
                "放锁失败，%.1fs 后自然过期：%s", self._lock.ttl_s, self._lock.key, exc_info=True
            )
        if interrupted:
            raise LockLost(self._lock.key) from exc

    async def _watch(self) -> None:
        lock = self._lock
        interval = lock.ttl_s / 3
        while True:
            await asyncio.sleep(interval)
            try:
                async with asyncio.timeout(max(lock._valid_until - time.monotonic(), 0)):
                    renewed = await lock.renew()
            except Exception:
                if time.monotonic() < lock._valid_until:
                    logger.warning("续锁失败，稍后重试：%s", lock.key, exc_info=True)
                    continue
                renewed = False
            if not renewed:
                self._lose()
                return

    def _lose(self) -> None:
        logger.warning("失去锁 %s（被别人占用，或一个 TTL 内没能续上），中断持有者", self._lock.key)
        if self._exiting or self._task is None:
            return
        self._cancelled = True
        self._task.cancel(msg=f"lost redis lock {self._lock.key}")
