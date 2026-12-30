from __future__ import annotations

from datetime import datetime

from .definition import Remind, RuleDef
from .model import BizAlert, EndReason, NoticeKind

__all__ = ["REMINDERS_MAX", "due"]

REMINDERS_MAX = 7

_COMES_BACK = frozenset({EndReason.BACK.value, EndReason.NEW_PERIOD.value})


def due(alert: BizAlert, d: RuleDef, now: datetime) -> NoticeKind | None:
    if alert.silenced(now):
        return None
    if alert.ended_at is not None:
        told = alert.told_level is not None and d.tell_recovery
        return NoticeKind.RECOVERED if told and alert.end_reason in _COMES_BACK else None
    if alert.told_level is None:
        return NoticeKind.FIRED
    if alert.told_level != alert.level:
        return NoticeKind.LEVEL
    if d.remind is Remind.NEVER or alert.reminders >= REMINDERS_MAX:
        return None
    fresh = alert.told_on is None or alert.data_date > alert.told_on
    return NoticeKind.REMINDER if fresh else None
