from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from ..configs import Level, Message, Problem
from ..db.session import Sessions
from ..settings import MonitoringSettings
from .access import Member
from .catalog import CatalogBook, Found
from .definition import Op, RuleDef, Threshold, problems
from .evaluate import live_rules
from .judging import Hit, hits
from .measuring import Point, Reading, Series
from .message import Item, compose
from .model import BizAlert, BizChannel
from .numbers import Numbers
from .query import RECENT_DAYS, month_start
from .readings import Readings
from .rules import too_many_objects
from .sources import SourceService

__all__ = ["Preview", "Previewer", "Reach", "Shown", "Told"]

GAPS_SHOWN = 5


@dataclass(frozen=True)
class Shown:
    reading: Reading
    level: Level | None


@dataclass(frozen=True)
class Reach:
    this_on: date | None
    last_on: date | None
    days: int


@dataclass(frozen=True)
class Told:
    level: Level
    message: Message
    channels: list[UUID]


@dataclass(frozen=True)
class Preview:
    found: Found | None
    problems: list[Problem]
    asked: bool = False
    day: date | None = None
    expected: date | None = None
    objects: list[Shown] = field(default_factory=list)
    count: int = 0
    firing: int = 0
    chosen: Reading | None = None
    series: Series | None = None
    last_month: list[Reading] = field(default_factory=list)
    reach: list[Reach | None] = field(default_factory=list)
    rising: list[Hit] = field(default_factory=list)
    told: Told | None = None
    gaps: list[str] = field(default_factory=list)
    gap_count: int = 0


class Previewer:
    def __init__(
        self,
        sessions: Sessions,
        *,
        sources: SourceService,
        catalogs: CatalogBook,
        readings: Readings,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._sources = sources
        self._catalogs = catalogs
        self._readings = readings
        self._settings = settings
        self._clock = clock

    async def of(
        self,
        who: Member,
        d: RuleDef,
        *,
        rule_uuid: UUID | None,
        chosen: str,
        offset: int,
        limit: int,
        last_month: bool = False,
    ) -> Preview:
        source = await self._sources.require()
        catalog = await self._catalogs.of(source.provider)
        found = catalog.find(d.metric)
        async with self._sessions() as s:
            channels = {*await s.scalars(select(BizChannel.channel_uuid))}
        wrong = problems(d, catalog, channels)
        if found is None:
            return Preview(None, wrong)
        who.must_see(found.metric.category)
        expected = catalog.expected([found.table.table], self._clock())
        async with self._readings.open(source) as db:
            numbers = Numbers(db, catalog)
            day = await numbers.day(found.table)
            if day is None or not _askable(d, found):
                return Preview(found, wrong, day=day, expected=expected)
            now = await numbers.now(d, found, day)
            if hit := too_many_objects(d, now.count, self._settings.biz_max_objects):
                wrong.append(hit)
            ordered = _ordered(d, now.readings)
            picked = next((x.reading for x in ordered if x.reading.key == chosen), None)
            picked = picked or (ordered[0].reading if ordered else None)
            series = await numbers.trace(d, found, day, picked.key) if picked else None
            silent = await numbers.silent(found, day)
            before = month_start(day) - timedelta(days=1)
            last = (await numbers.now(d, found, before)).readings if last_month else []
        up = hits(d, now.readings)
        ringing = await self._ringing(d, rule_uuid)
        return Preview(
            found,
            wrong,
            asked=True,
            day=day,
            expected=expected,
            objects=ordered[offset : offset + limit],
            count=now.count,
            firing=len(up),
            chosen=picked,
            series=series,
            last_month=last,
            reach=[_reach(level, series) if series else None for level in d.levels],
            rising=[h for h in up if h.reading.key not in ringing],
            told=_told(d, found, up, ordered, day),
            gaps=silent[:GAPS_SHOWN],
            gap_count=len(silent),
        )

    async def _ringing(self, d: RuleDef, rule_uuid: UUID | None) -> set[str]:
        if rule_uuid is None:
            return set()
        async with self._sessions() as s:
            live = await live_rules(s, [rule_uuid])
            if not live or live[0].definition.subject != d.subject:
                return set()
            rows = await s.scalars(
                select(BizAlert.object_key).where(
                    BizAlert.rule_uuid == rule_uuid, BizAlert.open_key.is_not(None)
                )
            )
            return {*rows}


def _askable(d: RuleDef, found: Found) -> bool:
    named = all(found.table.dimension(key) for key in (d.group, d.within) if key)
    return named and (not d.within or bool(d.only))


def _ordered(d: RuleDef, given: Sequence[Reading]) -> list[Shown]:
    lowest_first = d.levels[0].op is Op.BELOW
    shown = [Shown(r, level.level if (level := d.judge(r.value)) else None) for r in given]

    def rank(x: Shown) -> tuple[bool, bool, float]:
        value = x.reading.value
        missing = value is None
        return x.level is None, missing, 0 if value is None else value if lowest_first else -value

    return sorted(shown, key=rank)


def _reach(level: Threshold, series: Series) -> Reach | None:
    if level.value is None:
        return None

    def first(points: Sequence[Point]) -> date | None:
        return next((p.day for p in points if level.reached(p.value)), None)

    recent = series.current[-RECENT_DAYS:]
    return Reach(
        first(series.current),
        first(series.previous),
        sum(level.reached(p.value) for p in recent),
    )


def _told(
    d: RuleDef, found: Found, up: Sequence[Hit], ordered: Sequence[Shown], day: date
) -> Told | None:
    level = up[0].level if up else next((x for x in d.levels if x.value is not None), None)
    if level is None:
        return None
    items = [Item(h.reading.name, h.value) for h in up if h.level is level] or [
        Item(x.reading.name, None) for x in ordered[:1]
    ]
    message = compose(d, found, items or [Item("", None)], level.level, day)
    return Told(level.level, message, list(level.channels))
