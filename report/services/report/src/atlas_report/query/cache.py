from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypeVar
from uuid import UUID

from atlas_redis import FAIL_OPEN_FALLBACK, RedisClient

from ..db.redis_keys import RedisKeys
from .model import Scalar

__all__ = ["ResultCache", "digest", "jsonable"]

_RELEASE = (
    "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


def jsonable(v: Any) -> Scalar:
    if v is None or isinstance(v, bool | int | str):
        return v
    if isinstance(v, float):
        return v if v == v and v not in (float("inf"), float("-inf")) else None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return str(v)


def digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


class ResultCache:
    def __init__(self, redis: RedisClient | None, *, service: str) -> None:
        self._redis = redis.with_policy(fail_open=True) if redis is not None else None
        keys = RedisKeys(service)
        self._keys, self._locks = keys.results, keys.flights
        self._inflight: dict[str, asyncio.Future[Any]] = {}

    async def get_or_run(
        self,
        tenant: UUID,
        dataset: UUID,
        version: int,
        key_payload: Any,
        run: Callable[[], Awaitable[T]],
        *,
        ttl_s: int,
        wait_s: float,
        refresh: bool = False,
        dump: Callable[[T], Any],
        load: Callable[[Any], T],
    ) -> tuple[T, bool]:
        d = digest(key_payload)
        key = self._keys.key(dataset, f"v{version}", d, tenant=tenant)
        if ttl_s <= 0 or self._redis is None:
            return await run(), False
        if not refresh:
            hit = await self._get(key)
            if hit is not None:
                return load(hit), True
        mine = self._inflight.get(key)
        if mine is not None:
            return load(await asyncio.shield(mine)), True
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        self._inflight[key] = future
        try:
            value, cached = await self._flight(
                key, dataset, version, d, tenant, run, ttl_s, wait_s, refresh, dump, load
            )
            if not future.done():
                future.set_result(dump(value))
            return value, cached
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
                future.exception()
            raise
        finally:
            if self._inflight.get(key) is future:
                self._inflight.pop(key, None)

    async def _flight(
        self,
        key: str,
        dataset: UUID,
        version: int,
        d: str,
        tenant: UUID,
        run: Callable[[], Awaitable[T]],
        ttl_s: int,
        wait_s: float,
        refresh: bool,
        dump: Callable[[T], Any],
        load: Callable[[Any], T],
    ) -> tuple[T, bool]:
        assert self._redis is not None
        lock = self._locks.key(dataset, f"v{version}", d, tenant=tenant)
        token = uuid.uuid4().hex
        got = await self._redis.set(
            lock, token, px=int(wait_s * 1000), nx=True, key_pattern=self._pattern()
        )
        if got is FAIL_OPEN_FALLBACK:
            got = True
        if not got and not refresh:
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                await asyncio.sleep(0.2)
                hit = await self._get(key)
                if hit is not None:
                    return load(hit), True
        try:
            value = await run()
            await self._put(key, dump(value), ttl_s)
            return value, False
        finally:
            if got:
                await self._release(lock, token)

    def _pattern(self) -> str:
        return self._keys.pattern("*", has_tenant=True)

    async def _get(self, key: str) -> Any | None:
        assert self._redis is not None
        try:
            raw = await self._redis.get(key, key_pattern=self._pattern())
        except Exception:
            logger.warning("读取数缓存失败，当作没命中", exc_info=True)
            return None
        if raw is None or raw is FAIL_OPEN_FALLBACK:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    async def _put(self, key: str, value: Any, ttl_s: int) -> None:
        assert self._redis is not None
        try:
            await self._redis.set(
                key, json.dumps(value, ensure_ascii=False), ex=ttl_s, key_pattern=self._pattern()
            )
        except Exception:
            logger.warning("写取数缓存失败", exc_info=True)

    async def _release(self, lock: str, token: str) -> None:
        assert self._redis is not None
        try:
            await self._redis.eval(_RELEASE, 1, lock, token, key_pattern=self._pattern())
        except Exception:
            logger.warning("放开合并锁失败（过一会儿自己过期）", exc_info=True)
