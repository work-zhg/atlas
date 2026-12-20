"""进程内缓存：各处统一用它，不再各写一个模块级 dict（Demo 式代码排查 2026-12-17 #7）。

    ExpiringCache  每条带过期时间、有容量上限（满了先淘汰最久没用的）；过期的读不到，顺手删掉

两种用法：
  · 热路径缓存：put(key, value, ttl_s)，ttl 过了就重新取
  · 上游暂时不可用时的兜底：取到就 put(key, value, STALE_FOR_S)；取不到时 get 一下，有就沿用。
    ★ 兜底也有期限：上游挂太久就不再沿用（Key 被停用、授权收回之后不能一直按旧的放行）

★ 只管本进程：多副本之间不同步。配置类的（如系统功能模型）靠较短的 ttl 收敛，改的那个副本立即生效。
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from enum import Enum
from typing import Final, Literal

__all__ = ["MISS", "STALE_FOR_S", "ExpiringCache"]

#: 上游（模型平台、MCP 网关）暂时不可用时，上次取到的最多再沿用多久
STALE_FOR_S: Final = 600.0


class _Miss(Enum):
    MISS = "miss"


#: get 没命中（值本身可以是 None：「查过，没有」也要缓存）。用枚举成员：`is MISS` 之后类型检查能收窄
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
        """ttl_s <= 0：不缓存（顺手删掉旧的）。"""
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
