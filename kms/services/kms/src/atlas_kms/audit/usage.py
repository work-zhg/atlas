"""值对象 UsageStats：一把密钥的用量，都是从审计里现算的。"""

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
    """没有的算 0。"""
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
    #: 每个版本最近一次被解开（解密、换新）的时间：判断旧版本还有没有人在用
    last_read: dict[int, datetime] = field(default_factory=dict)
    #: 每个停用的版本，停用以来被拒了几次：被拒过就说明还有人在用
    denied_since: dict[int, int] = field(default_factory=dict)
    #: 每个调用方最近一次成功调用（不限时间）
    last_call: dict[str, datetime] = field(default_factory=dict)
    #: 统计时段内每个调用方：各操作成功次数、被拒、失败次数
    by_caller: dict[str, dict[str, Any]] = field(default_factory=dict)

    def denied_callers(self, granted: Collection[str]) -> list[tuple[str, dict[str, Any]]]:
        """不在这把密钥的调用方里、来调被拒的（例如评测脚本）。"""
        return [
            (caller, stats)
            for caller, stats in sorted(self.by_caller.items())
            if stats["not_granted"] and caller not in granted
        ]
