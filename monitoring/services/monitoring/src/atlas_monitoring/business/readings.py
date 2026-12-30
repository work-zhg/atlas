from __future__ import annotations

from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any
from uuid import UUID

from .model import Source
from .query import Statement
from .sources import SourceService
from .warehouse import TenantReader, TenantWarehouse

__all__ = ["Readings"]

KEEP_S = 60.0
KEEP_ROWS = 50_000

type Rows = list[tuple[Any, ...]]


class _Shelf:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._kept: OrderedDict[tuple[UUID, Statement], tuple[float, Rows]] = OrderedDict()
        self._rows = 0

    def get(self, key: tuple[UUID, Statement]) -> Rows | None:
        found = self._kept.get(key)
        if found is None:
            return None
        if self._clock() >= found[0]:
            self._drop(key)
            return None
        return found[1]

    def put(self, key: tuple[UUID, Statement], rows: Rows) -> None:
        self._drop(key)
        self._kept[key] = (self._clock() + KEEP_S, rows)
        self._rows += len(rows) + 1
        while self._rows > KEEP_ROWS and self._kept:
            self._drop(next(iter(self._kept)))

    def _drop(self, key: tuple[UUID, Statement]) -> None:
        gone = self._kept.pop(key, None)
        if gone is not None:
            self._rows -= len(gone[1]) + 1


class Readings:
    def __init__(
        self,
        sources: SourceService,
        warehouse: TenantWarehouse,
        clock: Callable[[], float],
    ) -> None:
        self._sources = sources
        self._warehouse = warehouse
        self._shelf = _Shelf(clock)

    @asynccontextmanager
    async def open(self, source: Source) -> AsyncIterator[TenantReader]:
        async with AsyncExitStack() as stack:
            yield _Remembering(self._shelf, source, self._connect(source, stack))

    def _connect(self, source: Source, stack: AsyncExitStack[Any]) -> Callable[[], Any]:
        async def connect() -> TenantReader:
            login = await self._sources.login(source)
            return await stack.enter_async_context(self._warehouse.open(login))

        return connect


class _Remembering:
    def __init__(self, shelf: _Shelf, source: Source, connect: Callable[[], Any]) -> None:
        self._shelf = shelf
        self._source = source.source_uuid
        self._connect = connect
        self._db: TenantReader | None = None

    async def rows(self, statement: Statement) -> Rows:
        key = (self._source, statement)
        found = self._shelf.get(key)
        if found is None:
            if self._db is None:
                self._db = await self._connect()
            found = await self._db.rows(statement)
            self._shelf.put(key, found)
        return found
