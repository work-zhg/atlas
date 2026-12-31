from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ..db.session import Sessions
from ..metrics import PrometheusClient
from ..rules import (
    Engine,
    ExpressionError,
    Level,
    RuleDef,
    main_column,
    object_key,
    parse,
    used_columns,
)
from ..rules.syntax import Column, Compare, Logic, Node, Number
from ..rules.versions import version_of
from .judging import label_columns
from .model import Alert

__all__ = ["Trend", "TrendReader"]

SPAN = timedelta(hours=48)
STEP_S = 900


@dataclass(frozen=True)
class Trend:
    title: str
    unit: str
    points: list[tuple[datetime, float]]
    thresholds: list[tuple[Level, float]]


class TrendReader:
    def __init__(
        self, sessions: Sessions, prometheus: PrometheusClient, clock: Callable[[], datetime]
    ) -> None:
        self._sessions = sessions
        self._prometheus = prometheus
        self._clock = clock

    async def of(self, alert: Alert) -> Trend | None:
        async with self._sessions() as s:
            version = await version_of(s, alert.rule_uuid, alert.version)
        if version is None:
            return None
        d = version.read()
        shown = next((c.shown for c in used_columns(d)), None)
        if shown is None:
            return None
        points = (
            await self._ranged(d, alert)
            if alert.engine == Engine.PROMQL.value
            else [(datetime.fromtimestamp(at, UTC), value) for at, value in alert.trace]
        )
        return Trend(shown.name, shown.unit, points, [*_thresholds(d)])

    async def _ranged(self, d: RuleDef, alert: Alert) -> list[tuple[datetime, float]]:
        end = alert.ended_at or self._clock()
        found = await self._prometheus.matrix(d.query, start=end - SPAN, end=end, step_s=STEP_S)
        return next(
            (
                [(datetime.fromtimestamp(at, UTC), value) for at, value in points]
                for labels, points in found
                if object_key(label_columns(labels), labels) == alert.object_key
            ),
            [],
        )


def _thresholds(d: RuleDef) -> Iterator[tuple[Level, float]]:
    main = main_column(d)
    for condition in d.conditions:
        try:
            tree = parse(condition.when)
        except ExpressionError:
            continue
        for limit in _limits(tree, main):
            yield condition.level, limit


def _limits(node: Node, main: str | None) -> Iterator[float]:
    match node:
        case Logic(_, left, right):
            yield from _limits(left, main)
            yield from _limits(right, main)
        case Compare(_, Column(name), Number(value)) | Compare(_, Number(value), Column(name)):
            if name == main:
                yield value
