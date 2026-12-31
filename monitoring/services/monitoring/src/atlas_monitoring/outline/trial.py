from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_base import AppError, iso

from ..access import Member
from ..alerts import Telling
from ..rules import (
    Column,
    Engine,
    ExpressionError,
    RuleDef,
    Table,
    facts_text,
    parse,
)
from ..wiring import Monitoring
from .names import ChannelNames
from .shapes import ColumnOut, TrialOut

__all__ = ["Trials", "column_out"]

SHOWN = 10


def column_out(column: Column) -> ColumnOut:
    return {
        "name": column.name,
        "kind": column.kind.value,
        "title": column.shown.name,
        "unit": column.shown.unit,
    }


class Trials:
    def __init__(self, who: Member, app: Monitoring, names: ChannelNames) -> None:
        self._who = who
        self._app = app
        self._names = names
        self._telling = Telling(app.settings)

    async def tolerant(self, engine: Engine, d: RuleDef, rule_uuid: UUID | None) -> TrialOut:
        try:
            return await self.of(engine, d, rule_uuid)
        except AppError as exc:
            return {"tried": False, "why_not": exc.message}

    async def of(
        self,
        engine: Engine,
        d: RuleDef,
        rule_uuid: UUID | None = None,
        *,
        whole: bool = True,
    ) -> TrialOut:
        found = await self._app.trials.run(self._who, engine, d.query)
        return await self.shown(engine, d, found.table, found.unpriced, rule_uuid, whole=whole)

    async def shown(
        self,
        engine: Engine,
        d: RuleDef,
        table: Table,
        unpriced: Sequence[str] = (),
        rule_uuid: UUID | None = None,
        *,
        whole: bool = True,
    ) -> TrialOut:
        judged = await self._app.trials.judge(engine, d, table, rule_uuid)
        fitted = table.fitted(d)
        out: TrialOut = {
            "tried": True,
            "count": len(table.rows),
            "columns": [column_out(c) for c in fitted.columns],
            "rows": [*table.rows[:SHOWN]],
            "data_until": iso(self._app.data.aware(table.until)) if table.until else None,
        }
        wrong = judged.problems
        if not whole:
            wrong = [p for p in wrong if p.field == "query" or p.field.endswith(".when")]
        if wrong:
            out["problems"] = [{"field": p.field, "message": p.message} for p in wrong]
        if unpriced:
            out["unpriced"] = [*unpriced]
        if all(_reads(fitted, c.when) for c in d.conditions):
            now = self._app.clock()
            at = self._telling.allowed(now, d.window)
            out["would_ring"] = {
                "count": len(judged.rising),
                "objects": [
                    {
                        "object": r.name,
                        "level": d.conditions[d.top(r.hits)].level,
                        "value": facts_text(fitted, r.row),
                    }
                    for r in judged.rising[:SHOWN]
                ],
                "channels": self._names.names(judged.channels),
            }
            if at > now and judged.rising:
                out["would_ring"]["tell_at"] = iso(at)
        return out


def _reads(d: RuleDef, when: str) -> bool:
    try:
        parse(when, d.kinds)
    except ExpressionError:
        return False
    return True
