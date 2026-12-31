from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog import TableInfo, TotalRule
from ..db.session import Sessions
from ..warehouse import Slice, Span, Staging, Warehouse
from .checks import Check, CheckContext, CheckReport, default_checks
from .model import CheckRecord, Filled, Release
from .repository import ReleaseRepository

__all__ = ["ReleaseService"]

RECENT_DAYS = 7


class ReleaseService:
    def __init__(
        self, sessions: Sessions, warehouse: Warehouse, checks: Sequence[Check] | None = None
    ) -> None:
        self._sessions = sessions
        self._warehouse = warehouse
        self._checks = tuple(checks) if checks is not None else default_checks()

    @staticmethod
    def staging(table: TableInfo, biz_date: date, tag: str) -> Staging:
        return Staging(table.spec(), biz_date, f"tp_{tag}")

    async def stage(self, staging: Staging) -> None:
        await self._warehouse.ensure(staging.table)
        await self._warehouse.add_temp(staging)

    async def check(
        self,
        table: TableInfo,
        staging: Staging,
        filled: Filled,
        totals: Sequence[tuple[TotalRule, TableInfo]],
        *,
        run_uuid: UUID,
        attempt_no: int,
        live: bool = False,
    ) -> tuple[CheckReport, int]:
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            recent = await repo.recent_rows(table.table_uuid, staging.biz_date, RECENT_DAYS)
            released = await repo.get(table.table_uuid, staging.biz_date)
        rows = await self._warehouse.rows(staging.slice)
        ctx = CheckContext(
            table=table,
            staging=staging,
            filled=filled,
            rows=rows,
            totals=totals,
            recent_rows=recent,
            current_rows=await self.rows_of(table, staging.biz_date) if released else None,
            warehouse=self._warehouse,
            live=live,
        )
        results = []
        # 逐个：固定的几项检查，都压在同一块数据上，不并行抢分析库
        for check in self._checks:
            if check.applies(ctx):
                results += await check.run(ctx)
        async with self._sessions() as s, s.begin():
            await ReleaseRepository(s).save_results(run_uuid, attempt_no, results)
        return CheckReport(tuple(results)), rows

    async def publish(self, staging: Staging, report: CheckReport) -> None:
        if report.blocked:
            raise ValueError("数据校验未通过，不能发布")
        await self.swap(staging)

    async def swap(self, staging: Staging) -> None:
        if await self._warehouse.exists(staging):
            await self._warehouse.replace(staging)

    async def register(
        self,
        session: AsyncSession,
        table: TableInfo,
        biz_date: date,
        *,
        run_uuid: UUID,
        rows: int,
        borrowed_from: date | None,
        data_until: datetime,
        settled: bool = True,
        source_mark: str | None = None,
    ) -> None:
        await ReleaseRepository(session).save(
            table_uuid=table.table_uuid,
            biz_date=biz_date,
            run_uuid=run_uuid,
            rows=rows,
            borrowed_from=borrowed_from,
            data_until=data_until,
            settled=settled,
            source_mark=source_mark,
        )

    async def same_as_released(
        self, table: TableInfo, biz_date: date, source_mark: str
    ) -> Release | None:
        released = await self.get(table, biz_date)
        return released if released and released.source_mark == source_mark else None

    async def abandon(self, staging: Staging) -> None:
        await self._warehouse.drop_temp(staging)

    async def rows_of(self, table: TableInfo, biz_date: date) -> int:
        return await self._warehouse.rows(Slice(table.spec(), biz_date))

    async def get(self, table: TableInfo, biz_date: date) -> Release | None:
        async with self._sessions() as s:
            return await ReleaseRepository(s).get(table.table_uuid, biz_date)

    async def latest_dates(self, tables: Iterable[TableInfo]) -> dict[UUID, date]:
        async with self._sessions() as s:
            return await ReleaseRepository(s).latest_dates([t.table_uuid for t in tables])

    async def snapshot_days(self, table: TableInfo) -> dict[date, date]:
        async with self._sessions() as s:
            return await ReleaseRepository(s).snapshot_days(table.table_uuid)

    async def unreleased(
        self, tables: Iterable[TableInfo], first: date, last: date, *, settled: bool = False
    ) -> list[tuple[TableInfo, date]]:
        items = list(tables)
        ids = [t.table_uuid for t in items]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            have = await repo.released_on(ids, first, last, settled=settled)
            ever = await repo.ever_released(ids)
        days = [date.fromordinal(n) for n in range(first.toordinal(), last.toordinal() + 1)]
        out = []
        for t in items:
            if t.span is Span.WHOLE:
                out += [] if t.table_uuid in ever else [(t, first)]
            else:
                out += [(t, d) for d in days if (t.table_uuid, d) not in have]
        return out

    async def forget_results(self, session: AsyncSession, run_uuids: Sequence[UUID]) -> None:
        await ReleaseRepository(session).forget_results(run_uuids)

    async def results(self, run_uuid: UUID) -> list[CheckRecord]:
        async with self._sessions() as s:
            return await ReleaseRepository(s).results(run_uuid)
