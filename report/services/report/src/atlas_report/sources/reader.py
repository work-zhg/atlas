from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_dataviews import Asker, ColumnType, Limits, ViewPermit, ViewQueries, ViewResult

from ..connections import (
    ConnectionService,
    DbError,
    DbErrorKind,
    PromSession,
    QuerySlots,
    SqlWriter,
)
from ..errors import Invalid
from ..i18n import t
from ..params import Params
from .gate import METRICS_SLOT
from .model import Column, Found, Origin, Place
from .own import one_query, trimmed
from .writer import ViewWriter

__all__ = ["MetricStore", "SourceReader"]

type AskProm[T] = Callable[[PromSession, int], Awaitable[T]]

_VIEW_TYPES = {
    ColumnType.TEXT: "text",
    ColumnType.NUMBER: "number",
    ColumnType.DATE: "date",
    ColumnType.TIME: "datetime",
}


@dataclass(frozen=True)
class MetricStore:
    session: PromSession | None
    slots: QuerySlots

    @property
    def connected(self) -> bool:
        return self.session is not None

    async def names(self) -> dict[str, tuple[str, str]]:
        return await self.session.metrics() if self.session is not None else {}

    async def aclose(self) -> None:
        if self.session is not None:
            await self.session.aclose()

    async def ask[T](self, tenant: UUID, fn: AskProm[T], limits: Params) -> T:
        if self.session is None:
            raise DbError(DbErrorKind.UNREACHABLE, t("source.noMetrics"))
        slot = await self.slots.acquire(
            tenant, METRICS_SLOT, limits.default_concurrency, wait_s=limits.slot_wait_s
        )
        async with slot:
            return await fn(self.session, limits.default_timeout_s)


class SourceReader:
    def __init__(
        self,
        connections: ConnectionService,
        views: ViewQueries,
        metrics: MetricStore,
        params: Callable[[], Awaitable[Params]],
    ) -> None:
        self.connections = connections
        self._views = views
        self._metrics = metrics
        self._params = params

    async def place(self, origin: Origin, conn_uuid: UUID | None) -> Place:
        if origin is not Origin.OWN:
            return Place(origin)
        if conn_uuid is None:
            raise Invalid("CONNECTION_REQUIRED", t("source.chooseOne"))
        return Place(origin, await self.connections.get(conn_uuid))

    def writer(self, place: Place) -> SqlWriter:
        if place.origin is Origin.VIEW:
            return ViewWriter()
        return self.connections.runner.dialect(place.source.kind).writer()

    def inner(self, place: Place, sql: str) -> str:
        if place.origin is Origin.VIEW:
            return trimmed(sql, "starrocks")
        dialect = self.connections.runner.dialect(place.source.kind)
        return dialect.embedded(one_query(sql, dialect.kind))

    async def all(
        self, place: Place, sql: str, who: Asker, permit: ViewPermit, *, limit: int
    ) -> Found:
        inner = self.inner(place, sql)
        if place.origin is Origin.VIEW:
            return await self.rows(place, inner, [], who, permit, limit=limit)
        text = f"SELECT * FROM (\n{inner}\n) AS d LIMIT {limit + 1}"
        return await self.rows(place, text, [], who, permit, limit=limit)

    async def rows(
        self,
        place: Place,
        sql: str,
        params: Sequence[Any],
        who: Asker,
        permit: ViewPermit,
        *,
        limit: int,
    ) -> Found:
        limits = await self._params()
        await self.connections.release_session()
        if place.origin is Origin.VIEW:
            seen = await self._views.run(sql, who, permit, Limits(limits.default_timeout_s, limit))
            return Found(
                columns=[
                    Column(c.name, _VIEW_TYPES[c.type], c.title, c.unit, _field(seen, c.name))
                    for c in seen.columns
                ],
                rows=seen.rows,
                more=seen.more,
                ms=seen.ms,
                sent=seen.checked.sent,
                until=seen.checked.until,
                views=seen.checked.views,
            )
        started = time.monotonic()
        found = await self.connections.runner.run(place.source, sql, params, system=limits)
        return Found(
            columns=[Column(n, x) for n, x in zip(found.columns, found.types, strict=True)],
            rows=found.rows[:limit],
            more=len(found.rows) > limit,
            ms=round((time.monotonic() - started) * 1000),
        )

    async def ask[T](self, place: Place, who: Asker, fn: AskProm[T]) -> T:
        limits = await self._params()
        await self.connections.release_session()
        if place.origin is Origin.METRICS:
            return await self._metrics.ask(who.tenant_uuid, fn, limits)
        return await self.connections.runner.query(place.source, fn, system=limits)


def _field(seen: ViewResult, column: str) -> str:
    meaning = seen.checked.columns.get(column.lower())
    return meaning.field if meaning is not None else ""
