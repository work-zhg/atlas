"""值对象 RetentionPolicy：审计记录保留多少天（系统参数 audit.retention_days，默认 180）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

__all__ = ["RetentionPolicy"]


@dataclass(frozen=True)
class RetentionPolicy:
    days: int

    def cutoff(self, now: datetime) -> datetime:
        """这个时刻之前的可以删。"""
        return now - timedelta(days=self.days)
