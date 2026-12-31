from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..rules import Remind, RuleDef, Window
from ..settings import MonitoringSettings, day_hours
from .model import STEADY, Alert, EndReason, NoticeKind

__all__ = ["REMINDERS_MAX", "Telling"]

REMINDERS_MAX = 7


class Telling:
    def __init__(self, settings: MonitoringSettings) -> None:
        self._settings = settings

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self._settings.timezone)

    def kind(self, alert: Alert, d: RuleDef, now: datetime) -> NoticeKind | None:
        if alert.silenced(now) or (alert.suppressed and alert.ended_at is None):
            return None
        if alert.ended_at is not None:
            told = alert.told_level is not None and alert.end_reason == EndReason.BACK.value
            return NoticeKind.RECOVERED if told and d.tell_recovery else None
        if alert.told_level is None or (
            alert.told_level == alert.level and {*alert.hits} - {*alert.told_hits}
        ):
            return NoticeKind.FIRED
        if alert.told_level != alert.level:
            return NoticeKind.LEVEL
        if d.remind is Remind.NEVER or alert.reminders >= REMINDERS_MAX:
            return None
        return NoticeKind.REMINDER

    def at(self, alert: Alert, d: RuleDef, now: datetime) -> datetime | None:
        if alert.ended_at is None and alert.silenced(now):
            return alert.silenced_until
        kind = self.kind(alert, d, now)
        if kind is None:
            return None
        if kind is NoticeKind.RECOVERED and alert.ended_at is not None:
            return self.allowed(max(alert.ended_at + STEADY, now), d.window)
        if kind is NoticeKind.REMINDER and alert.told_on is not None:
            start, _ = day_hours(self._settings.notify_hours)
            next_day = datetime.combine(alert.told_on + timedelta(days=1), start, self.zone)
            return self.allowed(max(next_day, now), Window.DAYTIME)
        return self.allowed(now, d.window)

    def plan(self, alert: Alert, d: RuleDef, now: datetime) -> None:
        alert.tell_at = self.at(alert, d, now)

    def told(self, alert: Alert, d: RuleDef, kind: NoticeKind, now: datetime) -> None:
        alert.told_level, alert.told_hits = alert.level, [*alert.hits]
        alert.told_on = now.astimezone(self.zone).date()
        alert.reminders = alert.reminders + 1 if kind is NoticeKind.REMINDER else 0
        alert.tell_at = None if alert.ended_at is not None else self.at(alert, d, now)

    def allowed(self, now: datetime, window: Window) -> datetime:
        if window is Window.ANYTIME:
            return now
        local = now.astimezone(self.zone)
        start, end = day_hours(self._settings.notify_hours)
        if start <= local.time() < end:
            return now
        day = local.date() + timedelta(days=0 if local.time() < start else 1)
        return datetime.combine(day, start, self.zone)
