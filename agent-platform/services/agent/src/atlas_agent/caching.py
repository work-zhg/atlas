from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from enum import Enum
from typing import Final, Literal

__all__ = ["MISS", "STALE_FOR_S", "ExpiringCache"]

STALE_FOR_S: Final = 600.0


class _Miss(Enum):
    MISS = "miss"


MISS: Final = _Miss.MISS


class ExpiringCache[K: Hashable, V]:
    def __init__(self, maxsize: int, *, clock: Callable[[], float] = time.monotonic) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize 要大于 0")
        self._maxsize = maxsize
        self._clock = clock
        self._items: OrderedDict[K, tuple[float, V]] = OrderedDict()

    def get(self, key: K) -> V | Literal[_Miss.MISS]:
        hit = self._items.get(key)
        if hit is None:
            return MISS
        if hit[0] <= self._clock():
            del self._items[key]
            return MISS
        self._items.move_to_end(key)
        return hit[1]

    def put(self, key: K, value: V, ttl_s: float) -> None:
        if ttl_s <= 0:
            self._items.pop(key, None)
            return
        self._items[key] = (self._clock() + ttl_s, value)
        self._items.move_to_end(key)
        while len(self._items) > self._maxsize:
            self._items.popitem(last=False)

    def pop(self, key: K) -> None:
        self._items.pop(key, None)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
