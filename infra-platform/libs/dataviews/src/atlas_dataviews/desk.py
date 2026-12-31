from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

from atlas_ucclient import Level

from .clock import DataClock, Fresh
from .contract import TENANT_COLUMN
from .errors import ViewMissing, ViewNotPlatform
from .model import Asker, DataView, Limits, ViewKind, ViewResult
from .permit import ViewPermit
from .queries import ViewQueries
from .rights import ViewRights
from .text import literal, quoted

__all__ = ["SeenView", "ViewDesk"]

ROWS_SHOWN = 100
COMPANIES_SHOWN = 200


@dataclass(frozen=True)
class SeenView:
    view: DataView
    fresh: Fresh | None
    level: Level
    owners: list[str]

    @property
    def readable(self) -> bool:
        return self.level >= Level.READ


class ViewDesk:
    def __init__(
        self,
        *,
        queries: ViewQueries,
        rights: ViewRights,
        permit: ViewPermit,
        clock: DataClock,
        connected: Callable[[], bool],
        seconds: Callable[[], int],
    ) -> None:
        self._queries = queries
        self._rights = rights
        self._permit = permit
        self._clock = clock
        self._connected = connected
        self._seconds = seconds

    @property
    def connected(self) -> bool:
        return self._connected()

    async def all(self, who: Asker) -> list[SeenView]:
        if not self.connected:
            return []
        return await self._seen(who, {v.name: v for v in await self._queries.views(who)})

    async def get(self, who: Asker, name: str) -> SeenView:
        return (await self._seen(who, {name: await self._view(who, name)}))[0]

    async def rows(self, who: Asker, name: str, day: date | None, company: str) -> ViewResult:
        view = await self._view(who, name)
        where = [f"{quoted(view.date_column)} = {literal(day)}"] if day else []
        if company:
            if view.kind is not ViewKind.PLATFORM:
                raise ViewNotPlatform()
            where.append(f"{quoted(TENANT_COLUMN)} = {literal(company)}")
        sql = f"SELECT * FROM {quoted(view.name)}"
        if where:
            sql += f" WHERE {' AND '.join(where)}"
        return await self._ask(who, sql, ROWS_SHOWN)

    async def companies(self, who: Asker, name: str) -> list[tuple[str, str]]:
        view = await self._view(who, name)
        if view.kind is not ViewKind.PLATFORM or view.column("tenant_name") is None:
            return []
        sql = (
            f"SELECT {TENANT_COLUMN}, MAX(tenant_name) AS tenant_name FROM {quoted(view.name)} "
            f"WHERE {quoted(view.date_column)} >= DATE_SUB(CURDATE(), INTERVAL 14 DAY) "
            f"GROUP BY {TENANT_COLUMN} ORDER BY 2"
        )
        found = await self._ask(who, sql, COMPANIES_SHOWN)
        return [(str(uuid), str(shown or uuid)) for uuid, shown in found.rows]

    async def _seen(self, who: Asker, views: Mapping[str, DataView]) -> list[SeenView]:
        levels = await self._rights.levels(who, views)
        fresh = await self._clock.of(views)
        owners = await self._rights.owners(
            who, [v for n, v in views.items() if levels.get(n, Level.NONE) < Level.READ]
        )
        return [
            SeenView(v, fresh.get(n), levels.get(n, Level.NONE), owners.get(n, []))
            for n, v in views.items()
        ]

    async def _view(self, who: Asker, name: str) -> DataView:
        found = {v.name: v for v in await self._queries.views(who)} if self.connected else {}
        if name not in found:
            raise ViewMissing()
        return found[name]

    async def _ask(self, who: Asker, sql: str, rows: int) -> ViewResult:
        return await self._queries.run(sql, who, self._permit, Limits(self._seconds(), rows))
