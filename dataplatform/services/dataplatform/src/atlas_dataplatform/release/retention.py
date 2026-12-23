"""Retention：清掉过期的日期块、没人要的临时块。每小时跑一次，每个副本都跑也没关系（删两遍结果一样）。

留几个月     按表的保留期；没写的一直留
快照         90 天内每天一份，更早的每月只留最后一天
临时块       不属于正在跑的尝试的
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, timedelta

from ..catalog import CatalogService, TableInfo
from ..db.session import Sessions
from ..warehouse import Span, Warehouse, WarehouseError, WarehouseErrorKind
from .repository import ReleaseRepository

__all__ = ["Retention", "expired"]

logger = logging.getLogger(__name__)


def _months_before(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, 1)


def expired(table: TableInfo, dates: Sequence[date], today: date) -> list[date]:
    """哪几天该清了。"""
    if table.span is Span.WHOLE:
        return []
    gone: set[date] = set()
    if table.retention_months is not None:
        first = _months_before(today, table.retention_months)
        gone |= {d for d in dates if d < first}
    if table.thin_after_days is not None:
        recent = today - timedelta(days=table.thin_after_days)
        keep: dict[tuple[int, int], date] = {}
        for d in dates:
            month = (d.year, d.month)
            keep[month] = max(d, keep.get(month, d))
        gone |= {d for d in dates if d < recent and keep[d.year, d.month] != d}
    return sorted(gone)


class Retention:
    def __init__(
        self,
        sessions: Sessions,
        warehouse: Warehouse,
        catalog: CatalogService,
        *,
        in_use: Callable[[], Awaitable[set[str]]],
    ) -> None:
        """in_use：正在跑的尝试用着哪些临时块。"""
        self._sessions = sessions
        self._warehouse = warehouse
        self._catalog = catalog
        self._in_use = in_use

    async def execute(self, today: date) -> None:
        # 逐个：分析库里的表，一张表各自的保留期、各自删
        for table in (await self._catalog.tables()).values():
            try:
                await self._table(table, today)
            except WarehouseError as exc:
                if exc.kind is not WarehouseErrorKind.REJECTED:
                    raise  # 分析库连不上：这一轮不做了
                logger.info("清理 %s 跳过：%s", table.code, exc)  # 表还没建过

    async def _table(self, table: TableInfo, today: date) -> None:
        async with self._sessions() as s:
            dates = await ReleaseRepository(s).dates(table.table_uuid)
        old = expired(table, dates, today)
        if old:
            await self._warehouse.drop_dates(table.spec(), old)
            async with self._sessions() as s, s.begin():
                await ReleaseRepository(s).forget(table.table_uuid, old)
            logger.info("%s 清掉 %s 天：%s … %s", table.code, len(old), old[0], old[-1])
        # ★ 先看分析库里有哪些，再查谁在用：名字总是先记进运行表、再去开块，
        #   所以这一眼看到的块，要是有人在用，后面一定查得到
        temps = await self._warehouse.temps(table.spec())
        if temps:
            used = await self._in_use()
            await self._warehouse.drop_temps(table.spec(), [n for n in temps if n not in used])
