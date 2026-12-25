from __future__ import annotations

from atlas_agent.caching import MISS, ExpiringCache


def test_expiry_capacity_and_none_values() -> None:
    now = [0.0]
    c: ExpiringCache[str, int | None] = ExpiringCache(2, clock=lambda: now[0])
    c.put("a", 1, 10)
    c.put("none", None, 10)
    assert c.get("a") == 1 and c.get("none") is None and c.get("x") is MISS
    c.get("none")
    c.put("b", 2, 10)
    assert c.get("a") is MISS and len(c) == 2
    now[0] = 11
    assert c.get("b") is MISS and c.get("none") is MISS and len(c) == 0
    c.put("z", 3, 0)
    assert c.get("z") is MISS
