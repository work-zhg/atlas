from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import datetime
from typing import Any, Final

from .contract import CATALOG_VIEW, FRESHNESS_VIEW
from .errors import ViewError, ViewsUnreadable, Why
from .model import DataView, Freshness, Limits, ViewKind
from .warehouse import Rows, ViewReader

__all__ = ["ViewCatalog"]

logger = logging.getLogger(__name__)

VIEWS_KEEP_S: Final = 60.0
FRESH_KEEP_S: Final = 10.0
OWN_LIMITS: Final = Limits(seconds=10, rows=20_000)


def _both(columns: str, view: str) -> str:
    return " UNION ALL ".join(
        f"SELECT '{kind.value}' AS kind, {columns} FROM `{kind.database}`.`{view}`"
        for kind in ViewKind
    )


VIEWS_SQL: Final = _both("`view_name`, `definition`", CATALOG_VIEW)
FRESHNESS_SQL: Final = _both(
    "`table_name`, `data_until`, `released_at`, `reconciled`", FRESHNESS_VIEW
)
COLUMNS_SQL: Final = (
    "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME FROM information_schema.columns "
    f"WHERE TABLE_SCHEMA IN ({', '.join(f"'{kind.database}'" for kind in ViewKind)})"
)


class _Kept[T]:
    def __init__(
        self, load: Callable[[], Awaitable[T]], keep_s: float, clock: Callable[[], float]
    ) -> None:
        self._load = load
        self._keep_s = keep_s
        self._clock = clock
        self._lock = asyncio.Lock()
        self._value: T | None = None
        self._until = float("-inf")

    async def get(self) -> T:
        if self._value is not None and self._clock() < self._until:
            return self._value
        async with self._lock:
            if self._value is None or self._clock() >= self._until:
                self._value = await self._load()
                self._until = self._clock() + self._keep_s
            return self._value


class ViewCatalog:
    def __init__(
        self,
        reader: ViewReader,
        *,
        views_keep_s: float = VIEWS_KEEP_S,
        fresh_keep_s: float = FRESH_KEEP_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._reader = reader
        self._views = _Kept(self._read_views, views_keep_s, clock)
        self._freshness = _Kept(self._read_freshness, fresh_keep_s, clock)

    async def views(self) -> Mapping[str, DataView]:
        return await self._views.get()

    async def freshness(self) -> Mapping[str, Freshness]:
        return await self._freshness.get()

    async def until(self, views: Collection[str]) -> datetime:
        fresh = await self.freshness()
        found = [fresh[name].until for name in views if name in fresh]
        if not found or len(found) < len(views):
            raise ViewsUnreadable(Why.NO_DATA)
        return min(found)

    async def _read_views(self) -> Mapping[str, DataView]:
        listed, columns = await asyncio.gather(self._rows(VIEWS_SQL), self._rows(COLUMNS_SQL))
        actual: dict[tuple[str, str], set[str]] = {}
        for database, view, column in columns.rows:
            actual.setdefault((str(database), str(view)), set()).add(str(column))
        views = [v for row in listed.rows if (v := _view(row)) is not None]
        repeated = {n for n, count in Counter(v.name for v in views).items() if count > 1}
        out = {}
        for view in views:
            have = frozenset(actual.get((view.kind.database, view.name), ()))
            if view.name in repeated or not view.fits(have):
                logger.error("视图目录里的 %s（%s）不合约定，当作不存在", view.name, view.kind)
                continue
            out[view.name] = view
        return out

    async def _read_freshness(self) -> Mapping[str, Freshness]:
        found = await self._rows(FRESHNESS_SQL)
        return {
            str(name): Freshness(_moment(until), str(released_at), bool(reconciled))
            for _, name, until, released_at, reconciled in found.rows
            if until is not None
        }

    async def _rows(self, text: str) -> Rows:
        try:
            return await self._reader.rows(text, OWN_LIMITS)
        except ViewsUnreadable:
            raise
        except ViewError as exc:
            logger.warning("读不了视图目录：%s", exc.message)
            raise ViewsUnreadable(Why.UNREACHABLE) from exc


def _view(row: tuple[Any, ...]) -> DataView | None:
    kind, name, saved = row
    try:
        return DataView.load(str(name), ViewKind(str(kind)), str(saved))
    except (KeyError, TypeError, ValueError):
        logger.exception("视图目录里的 %s 读不懂，当作不存在", name)
        return None


def _moment(value: Any) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
