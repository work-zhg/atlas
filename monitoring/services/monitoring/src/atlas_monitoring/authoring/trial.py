from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from atlas_base import utcnow
from atlas_dataviews import ModelPrices, PersonPermit
from sqlalchemy import select

from ..access import Member
from ..alerts import Alert, Reading, Telling, readings, urgent
from ..db.session import Sessions
from ..i18n import t
from ..notify.message import Item, Told, Words, compose
from ..notify.model import Channel
from ..notify.planner import page_link
from ..rules import (
    Engine,
    Level,
    Problem,
    RuleDef,
    Table,
    condition_text,
    facts_text,
    problems,
    table_problems,
)
from ..rules.engines import RuleQueries
from ..rules.live import LiveRule
from ..settings import MonitoringSettings

__all__ = ["Judged", "Note", "Trial", "TrialService"]

_NOBODY = UUID(int=0)


@dataclass(frozen=True)
class Trial:
    table: Table
    unpriced: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Note:
    words: Words
    channels: list[UUID]


@dataclass(frozen=True)
class Judged:
    problems: list[Problem]
    conditions: list[str]
    levels: list[Level | None]
    rising: list[Reading]
    channels: list[UUID]
    note: Note | None


class TrialService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        queries: RuleQueries,
        permit: PersonPermit,
        prices: ModelPrices,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._queries = queries
        self._permit = permit
        self._prices = prices
        self._settings = settings
        self._telling = Telling(settings)
        self._clock = clock

    async def run(self, who: Member, engine: Engine, query: str) -> Trial:
        who.must_configure()
        if engine is Engine.PROMQL:
            who.must_run_platform()
            return Trial(await self._queries.promql(query))
        table = await self._queries.sql(query, who.asker, self._permit)
        free = await self._prices.missing(table.views, table.used, who.asker, self._permit)
        return Trial(table, free)

    async def judge(
        self, engine: Engine, d: RuleDef, table: Table, rule_uuid: UUID | None
    ) -> Judged:
        promql = engine is Engine.PROMQL
        async with self._sessions() as s:
            own = {*await s.scalars(select(Channel.channel_uuid))}
            ringing = {
                *await s.scalars(
                    select(Alert.object_key).where(
                        Alert.rule_uuid == rule_uuid, Alert.open_key.is_not(None)
                    )
                )
            }
        d = table.fitted(d)
        wrong = [
            *table_problems(table, self._settings.biz_max_objects, promql=promql),
            *problems(d, engine, own),
        ]
        live = LiveRule(rule_uuid or _NOBODY, _NOBODY, d.name, None, True, 0, "", d)
        found = readings(live, table)
        over = urgent(live, found)
        bad = {p.field for p in wrong}
        valid = [i for i in range(len(d.conditions)) if f"conditions.{i}.when" not in bad]
        shown = self._reached(d, over) if over else self._sketch(d, found, valid)
        return Judged(
            problems=wrong,
            conditions=[condition_text(d, c) for c in d.conditions],
            levels=[d.conditions[d.top(r.hits)].level if r.hits else None for r in found],
            rising=[r for r in over if r.key not in ringing],
            channels=[c for c in d.targets(sorted({i for r in over for i in r.hits})) if c in own],
            note=self._note(engine, d, table, *shown, own) if shown else None,
        )

    @staticmethod
    def _reached(d: RuleDef, over: Sequence[Reading]) -> tuple[list[Item], list[int]]:
        level = d.conditions[d.top(over[0].hits)].level
        same = [r for r in over if d.conditions[d.top(r.hits)].level is level]
        items = [Item(r.name, facts_text(d, r.row)) for r in same]
        return items, sorted({i for r in same for i in r.hits})

    @staticmethod
    def _sketch(
        d: RuleDef, found: Sequence[Reading], valid: Sequence[int]
    ) -> tuple[list[Item], list[int]] | None:
        if not valid:
            return None
        return [Item(found[0].name if found else "", t("rule.valueThen"))], [valid[0]]

    def _note(
        self,
        engine: Engine,
        d: RuleDef,
        table: Table,
        items: Sequence[Item],
        hits: Sequence[int],
        own: Collection[UUID],
    ) -> Note:
        until = table.until
        if until is not None and until.tzinfo is None:
            until = until.replace(tzinfo=self._telling.zone)
        told = Told(
            rule=d.name or t("rule.unnamed"),
            level=d.conditions[d.top(hits)].level,
            items=items,
            conditions=[condition_text(d, d.conditions[i]) for i in hits],
            since=utcnow() if engine is Engine.PROMQL else None,
            until=until,
        )
        words = compose(told, self._telling.zone, page_link(self._settings))
        return Note(words, [c for c in d.targets(hits) if c in own])
