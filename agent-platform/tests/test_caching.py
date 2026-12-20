"""进程内缓存组件（atlas_agent/caching.py）：容量上限、过期删除、None 也能缓存。"""

from __future__ import annotations

from atlas_agent.caching import MISS, ExpiringCache


def test_expiry_capacity_and_none_values() -> None:
    now = [0.0]
    c: ExpiringCache[str, int | None] = ExpiringCache(2, clock=lambda: now[0])
    c.put("a", 1, 10)
    c.put("none", None, 10)  # 「查过，没有」也要缓存
    assert c.get("a") == 1 and c.get("none") is None and c.get("x") is MISS
    # 满了先淘汰最久没用的：刚读过 none，再放 b 时淘汰 a
    c.get("none")
    c.put("b", 2, 10)
    assert c.get("a") is MISS and len(c) == 2
    # 过期的读不到，顺手删掉（不会越积越多）
    now[0] = 11
    assert c.get("b") is MISS and c.get("none") is MISS and len(c) == 0
    # ttl <= 0 不缓存
    c.put("z", 3, 0)
    assert c.get("z") is MISS
