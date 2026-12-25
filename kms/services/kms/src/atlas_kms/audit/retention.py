from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

__all__ = ["RetentionPolicy"]


@dataclass(frozen=True)
class RetentionPolicy:
    days: int

    def cutoff(self, now: datetime) -> datetime:
        return now - timedelta(days=self.days)
