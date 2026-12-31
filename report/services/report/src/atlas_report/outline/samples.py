from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from uuid import UUID

from atlas_servicekit import Sessions, transaction
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller
from ..dashboards import Bound
from ..i18n import t
from ..query import Compare, Condition, QueryFailure, QueryResult, QueryService, StructuredQuery
from .shapes import SampleOut

__all__ = ["Samples", "read", "sampled"]

_AT_ONCE = 4
_WAIT_S = 20.0
_ROWS = 5


def sampled(result: QueryResult, rows: int = _ROWS) -> SampleOut:
    out: SampleOut = {
        "tried": True,
        "columns": [c.label for c in result.columns],
        "rows": len(result.rows),
        "sample": result.rows[:rows],
    }
    if result.truncated:
        out["cut"] = True
    if result.compare_rows is not None:
        out["before"] = result.compare_rows[:rows]
    if result.compare_note:
        out["note"] = result.compare_note
    if result.data_until:
        out["data_until"] = result.data_until
    if result.late:
        out["late"] = True
    if result.unpriced:
        out["unpriced"] = True
    return out


async def read(
    query: QueryService,
    caller: Caller,
    q: StructuredQuery,
    conditions: list[Condition],
    compare: Compare | None,
    rows: int = _ROWS,
) -> SampleOut:
    try:
        result = await query.run(caller, q, conditions, compare=None if q.dims else compare)
    except QueryFailure as exc:
        return {"tried": False, "why_not": exc.message}
    return sampled(result, rows)


class Samples:
    def __init__(self, sessions: Sessions, query: Callable[[AsyncSession], QueryService]) -> None:
        self._sessions = sessions
        self._query = query
        self._running: set[asyncio.Task[SampleOut]] = set()

    async def of(self, caller: Caller, charts: Mapping[UUID, Bound]) -> dict[UUID, SampleOut]:
        if not charts:
            return {}
        gate, closed = asyncio.Semaphore(_AT_ONCE), asyncio.Event()

        async def one(bound: Bound) -> SampleOut:
            async with gate:
                return _not_yet() if closed.is_set() else await self._one(caller, bound)

        tasks = {uuid: asyncio.create_task(one(bound)) for uuid, bound in charts.items()}
        for task in tasks.values():
            self._running.add(task)
            task.add_done_callback(self._running.discard)
        done, _ = await asyncio.wait(tasks.values(), timeout=_WAIT_S)
        closed.set()
        return {u: task.result() if task in done else _not_yet() for u, task in tasks.items()}

    async def _one(self, caller: Caller, bound: Bound) -> SampleOut:
        compare = (bound.view.get("options") or {}).get("compare")
        async with transaction(self._sessions) as session:
            return await read(
                self._query(session),
                caller,
                bound.query,
                bound.conditions,
                Compare(compare) if compare else None,
            )

    async def aclose(self) -> None:
        running = [*self._running]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


def _not_yet() -> SampleOut:
    return {"tried": False, "why_not": t("outline.stillReading")}
