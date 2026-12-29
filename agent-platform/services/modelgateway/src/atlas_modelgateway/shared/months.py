from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from atlas_base import DEFAULT_TIMEZONE

__all__ = ["month_start"]


def month_start(moment: datetime) -> datetime:
    here = moment.astimezone(ZoneInfo(DEFAULT_TIMEZONE))
    return here.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
