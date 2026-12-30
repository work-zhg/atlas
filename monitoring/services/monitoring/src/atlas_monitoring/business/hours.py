from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..settings import MonitoringSettings, day_hours
from .definition import Window

__all__ = ["allowed_from"]


def allowed_from(now: datetime, window: Window, settings: MonitoringSettings) -> datetime:
    if window is Window.ANYTIME:
        return now
    zone = ZoneInfo(settings.timezone)
    local = now.astimezone(zone)
    start, end = day_hours(settings.notify_hours)
    if start <= local.time() < end:
        return now
    day = local.date() + timedelta(days=0 if local.time() < start else 1)
    return datetime.combine(day, start, zone)
