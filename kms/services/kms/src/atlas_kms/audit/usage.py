from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypedDict

__all__ = ["UsageCounts", "UsageStats"]


class UsageCounts(TypedDict):
    """一段时间里：各操作成功几次，被拒、失败几次。"""

    encrypt: int
    decrypt: int
    rewrap: int
    data_key: int
    denied: int
    failed: int


def usage_counts(stats: Mapping[str, Any]) -> UsageCounts:
    return {
        "encrypt": stats.get("encrypt", 0),
        "decrypt": stats.get("decrypt", 0),
        "rewrap": stats.get("rewrap", 0),
        "data_key": stats.get("data_key", 0),
        "denied": stats.get("denied", 0),
        "failed": stats.get("failed", 0),
    }


@dataclass(frozen=True)
class UsageStats:
    last_read: dict[int, datetime] = field(default_factory=dict)
    denied_since: dict[int, int] = field(default_factory=dict)
    last_call: dict[str, datetime] = field(default_factory=dict)
    by_caller: dict[str, dict[str, Any]] = field(default_factory=dict)

    def denied_callers(self, granted: Collection[str]) -> list[tuple[str, dict[str, Any]]]:
        return [
            (caller, stats)
            for caller, stats in sorted(self.by_caller.items())
            if stats["not_granted"] and caller not in granted
        ]
