from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID

from ..configs import Level
from .catalog import Found
from .definition import Op, RuleDef, Span, Threshold
from .measuring import Reading
from .message import about
from .model import BizAlert, EndReason
from .query import month_start

__all__ = ["Hit", "Judge", "Moves", "hits"]


@dataclass(frozen=True)
class Hit:
    reading: Reading
    level: Threshold

    @property
    def value(self) -> float:
        return self.reading.value or 0


@dataclass
class Moves:
    kept: list[BizAlert] = field(default_factory=list)
    ended: list[BizAlert] = field(default_factory=list)
    opened: list[BizAlert] = field(default_factory=list)


def hits(d: RuleDef, given: Sequence[Reading]) -> list[Hit]:
    found = [Hit(r, level) for r in given if (level := d.judge(r.value)) is not None]
    return sorted(found, key=_urgency)


def _urgency(hit: Hit) -> tuple[bool, float]:
    return (
        hit.level.level is not Level.CRITICAL,
        -hit.value if hit.level.op is Op.ABOVE else hit.value,
    )


class Judge:
    def __init__(
        self,
        rule_uuid: UUID,
        category: str,
        definition: RuleDef,
        found: Found,
        day: date,
        now: datetime,
    ) -> None:
        self._rule_uuid = rule_uuid
        self._category = category
        self._d = definition
        self._found = found
        self._day = day
        self._now = now

    def step(self, given: Sequence[Reading], alerts: Sequence[BizAlert], most: int) -> Moves:
        moves = Moves()
        open_now = {a.object_key: a for a in alerts}
        absent = open_now.keys() - {r.key for r in given}
        nothing = self._found.metric.measure({})
        everything = [
            *given,
            *(Reading(k, open_now[k].object_name, nothing) for k in sorted(absent)),
        ]
        fresh: list[Reading] = []
        for reading in everything:
            alert = open_now.get(reading.key)
            level = self._d.judge(reading.value)
            if alert is None:
                fresh.append(reading)
            elif self._new_period(alert):
                moves.ended.append(self._end(alert, EndReason.NEW_PERIOD, reading))
                fresh.append(reading)
            elif level is None:
                moves.ended.append(self._end(alert, EndReason.BACK, reading))
            else:
                moves.kept.append(self._renew(alert, Hit(reading, level)))
        room = max(most - len(moves.kept), 0)
        moves.opened = [self._open(hit) for hit in hits(self._d, fresh)[:room]]
        return moves

    def _new_period(self, alert: BizAlert) -> bool:
        return self._d.span is Span.MONTH and month_start(alert.data_date) != month_start(self._day)

    def _end(self, alert: BizAlert, why: EndReason, reading: Reading) -> BizAlert:
        alert.open_key, alert.ended_at, alert.end_reason = None, self._now, why.value
        alert.ended_value, alert.data_date = reading.value, self._day
        return alert

    def _renew(self, alert: BizAlert, hit: Hit) -> BizAlert:
        alert.rule_name = self._d.name
        alert.object_name, alert.value = self._name(hit.reading), hit.value
        alert.level, alert.data_date = hit.level.level.value, self._day
        alert.about = about(self._d, self._found, hit.level)
        return alert

    def _name(self, reading: Reading) -> str:
        if self._d.group:
            return reading.name
        return "、".join(p.name or p.key for p in self._d.only)

    def _open(self, hit: Hit) -> BizAlert:
        return BizAlert(
            rule_uuid=self._rule_uuid,
            rule_name=self._d.name,
            category=self._category,
            object_key=hit.reading.key,
            object_name=self._name(hit.reading),
            open_key=f"{self._rule_uuid}:{hit.reading.key}",
            level=hit.level.level.value,
            value=hit.value,
            about=about(self._d, self._found, hit.level),
            data_date=self._day,
            started_on=self._day,
            started_at=self._now,
            reminders=0,
        )
