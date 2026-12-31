from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..rules import (
    Column,
    ColumnKind,
    Engine,
    Level,
    Row,
    Table,
    condition_text,
    facts_text,
    main_column,
    object_key,
    object_name,
)
from ..rules.live import LiveRule
from .model import STEADY, Alert, EndReason

__all__ = ["Judge", "Moves", "Reading", "label_columns", "readings", "urgent"]

TRACE_MAX = 200


@dataclass(frozen=True)
class Reading:
    key: str
    name: str
    row: Row
    hits: tuple[int, ...]
    since: datetime | None = None
    suppressed: bool = False


def readings(live: LiveRule, table: Table) -> list[Reading]:
    d, columns = live.definition, table.columns
    return [
        Reading(object_key(columns, r), object_name(columns, r), r, tuple(d.hits(r)))
        for r in table.rows
    ]


class _Over(Protocol):
    @property
    def row(self) -> Row: ...

    @property
    def hits(self) -> Sequence[int]: ...


def urgent[Found: _Over](live: LiveRule, found: Iterable[Found]) -> list[Found]:
    d = live.definition
    main = main_column(d)

    def urgency(one: Found) -> tuple[bool, float]:
        value = one.row.get(main) if main else None
        size = value if isinstance(value, int | float) else 0.0
        when = d.conditions[d.top(one.hits)]
        return when.level is not Level.CRITICAL, size if "<" in when.when else -size

    return sorted((r for r in found if r.hits), key=urgency)


@dataclass
class Moves:
    kept: list[Alert] = field(default_factory=list)
    ended: list[Alert] = field(default_factory=list)
    opened: list[Alert] = field(default_factory=list)

    @property
    def all(self) -> list[Alert]:
        return [*self.kept, *self.ended, *self.opened]


class Judge:
    def __init__(
        self, live: LiveRule, engine: Engine, now: datetime, until: datetime | None = None
    ) -> None:
        self._live = live
        self._engine = engine
        self._now = now
        self._until = until

    def step(self, found: Sequence[Reading], alerts: Sequence[Alert]) -> Moves:
        moves = Moves()
        given = {r.key: r for r in found}
        mine = {a.object_key: a for a in alerts if a.open_key is not None}
        lately = {
            a.object_key: a
            for a in sorted(alerts, key=lambda a: a.ended_at or self._now)
            if a.open_key is None and self._comes_back(a)
        }
        for key, alert in mine.items():
            reading = given.get(key)
            if reading is not None and reading.hits:
                moves.kept.append(self.renew(alert, reading))
            else:
                moves.ended.append(self.end(alert, reading))
        for reading in urgent(self._live, found):
            if reading.key in mine:
                continue
            if (old := lately.get(reading.key)) is not None:
                old.open_key, old.ended_at = self._open_key(reading), None
                old.end_reason = old.ended_value = None
                moves.kept.append(self.renew(old, reading))
            else:
                moves.opened.append(self.open(reading))
        return moves

    def _comes_back(self, alert: Alert) -> bool:
        return (
            alert.ended_at is not None
            and alert.end_reason == EndReason.BACK.value
            and self._now - alert.ended_at < STEADY
        )

    def _open_key(self, reading: Reading) -> str:
        return f"{self._live.rule_uuid}:{reading.key}"

    def open(self, reading: Reading) -> Alert:
        alert = Alert(
            rule_uuid=self._live.rule_uuid,
            engine=self._engine.value,
            object_key=reading.key,
            open_key=self._open_key(reading),
            started_at=reading.since or self._now,
            told_hits=[],
            trace=[],
            silence_ids=[],
            reminders=0,
        )
        return self.renew(alert, reading)

    def renew(self, alert: Alert, reading: Reading) -> Alert:
        d = self._live.definition
        top = d.conditions[d.top(reading.hits)]
        alert.rule_name, alert.object_name = self._live.name, reading.name
        alert.level, alert.hits = top.level.value, [*reading.hits]
        alert.version, alert.views = self._live.version, self._live.views
        alert.suppressed = reading.suppressed
        self._measure(alert, reading.row)
        alert.about = {
            "value": facts_text(d, reading.row),
            "condition": condition_text(d, top),
        }
        return alert

    def end(self, alert: Alert, reading: Reading | None) -> Alert:
        alert.open_key, alert.ended_at = None, self._now
        same = alert.version == self._live.version
        alert.end_reason = (EndReason.BACK if same else EndReason.CHANGED).value
        if reading is not None:
            value = alert.value
            self._measure(alert, reading.row)
            alert.value, alert.ended_value = value, alert.value
        return alert

    def _measure(self, alert: Alert, row: Row) -> None:
        name = main_column(self._live.definition)
        value = row.get(name) if name else None
        alert.row, alert.data_until = row, self._until
        alert.value = float(value) if isinstance(value, int | float) else None
        if alert.value is not None and self._engine is Engine.SQL:
            at = (self._until or self._now).timestamp()
            alert.trace = _thinned([*(alert.trace or []), [at, alert.value]])


def _thinned(points: list[list[float]]) -> list[list[float]]:
    if len(points) <= TRACE_MAX:
        return points
    return [*points[:-1][::2], points[-1]]


def label_columns(labels: Iterable[str]) -> list[Column]:
    return [Column(name=n, kind=ColumnKind.TEXT) for n in sorted(labels)]
