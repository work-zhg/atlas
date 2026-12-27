from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Coroutine, Hashable, Mapping, Sequence
from typing import Any

__all__ = ["BatchCache"]


class BatchCache[K: Hashable, V]:
    def __init__(self, maxsize: int = 10_000) -> None:
        self._maxsize = maxsize
        self._rows: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._inflight: dict[K, asyncio.Task[Mapping[K, V]]] = {}
        self._generation = 0

    async def get(
        self,
        key: K,
        ttl_s: float,
        load: Callable[[], Coroutine[Any, Any, V]],
        *,
        keep: Callable[[V], bool] = lambda _: True,
    ) -> V:
        async def one(_missing: Sequence[K]) -> Mapping[K, V]:
            return {key: await load()}

        return (await self.get_many([key], ttl_s, one, keep=keep))[key]

    async def get_many(
        self,
        keys: Collection[K],
        ttl_s: float,
        load: Callable[[Sequence[K]], Coroutine[Any, Any, Mapping[K, V]]],
        *,
        keep: Callable[[V], bool] = lambda _: True,
    ) -> dict[K, V]:
        now = time.monotonic()
        out: dict[K, V] = {}
        waiting: dict[K, asyncio.Task[Mapping[K, V]]] = {}
        missing: list[K] = []
        for key in dict.fromkeys(keys):
            row = self._rows.get(key)
            if row is not None and row[0] > now:
                self._rows.move_to_end(key)
                out[key] = row[1]
            elif (running := self._inflight.get(key)) is not None:
                waiting[key] = running
            else:
                missing.append(key)
        if missing:
            task = asyncio.create_task(self._load(missing, ttl_s, load, keep))
            for key in missing:
                self._inflight[key] = waiting[key] = task

            def done(t: asyncio.Task[Any]) -> None:
                for key in missing:
                    if self._inflight.get(key) is t:
                        del self._inflight[key]
                if not t.cancelled():
                    t.exception()

            task.add_done_callback(done)
        for key, task in waiting.items():
            out[key] = (await asyncio.shield(task))[key]
        return out

    async def _load(
        self,
        keys: Sequence[K],
        ttl_s: float,
        load: Callable[[Sequence[K]], Coroutine[Any, Any, Mapping[K, V]]],
        keep: Callable[[V], bool],
    ) -> Mapping[K, V]:
        generation = self._generation
        values = await load(keys)
        if ttl_s > 0 and generation == self._generation:
            until = time.monotonic() + ttl_s
            for key in keys:
                if keep(values[key]):
                    self._rows[key] = (until, values[key])
                    self._rows.move_to_end(key)
            while len(self._rows) > self._maxsize:
                self._rows.popitem(last=False)
        return values

    def forget(self, key: K) -> None:
        self._rows.pop(key, None)
        self._inflight.pop(key, None)

    def forget_older(self, key: K, *, age_s: float, ttl_s: float) -> bool:
        row = self._rows.get(key)
        if row is None or row[0] - time.monotonic() > ttl_s - age_s:
            return False
        self.forget(key)
        return True

    def clear(self) -> None:
        self._generation += 1
        self._rows.clear()
        self._inflight.clear()
