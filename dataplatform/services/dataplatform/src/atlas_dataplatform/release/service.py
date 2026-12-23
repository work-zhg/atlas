"""ReleaseService：本领域的唯一入口（c4-model/dataplatform/code-release.html）。

    开临时块 → 检查 → 换上 → 登记 → 更新「数据更新情况」

★ publish 只收检查全过的报告，没有「先换上再说」的口子。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog import TableInfo, TotalRule
from ..db.session import Sessions
from ..warehouse import Slice, Span, Staging, Warehouse
from .checks import Check, CheckContext, CheckReport, default_checks
from .model import CheckRecord, Filled, Release
from .repository import ReleaseRepository

__all__ = ["ReleaseService", "Released"]

#: 波动和前几天比
RECENT_DAYS = 7
FRESHNESS_TABLE = "data_freshness"


@dataclass(frozen=True)
class Released:
    """一个主题更新到哪天。"""

    biz_date: date | None
    released_at: datetime | None


class ReleaseService:
    def __init__(
        self, sessions: Sessions, warehouse: Warehouse, checks: Sequence[Check] | None = None
    ) -> None:
        self._sessions = sessions
        self._warehouse = warehouse
        self._checks = tuple(checks) if checks is not None else default_checks()
        #: 表 → 上次写进「数据更新情况」的内容。只为少写几遍：重启后每张多写一次，内容一样
        self._shown: dict[str, tuple[date, datetime]] = {}

    # ───────────────────────────── 开块、检查、换上

    @staticmethod
    def staging(table: TableInfo, biz_date: date, tag: str) -> Staging:
        """这次尝试的临时块叫什么。先记下来，再去开。"""
        return Staging(table.spec(), biz_date, f"tp_{tag}")

    async def stage(self, staging: Staging) -> None:
        """先让分析库里的表和目录里的定义一致（没有就建、少列就加），再开一块空的。"""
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
    ) -> tuple[CheckReport, int]:
        """逐项跑，结果全部存下来。返回报告和临时块的行数。"""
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
            # ★ 数分析库里现在的，不用当时登记的行数：关闭企业会删掉它的行，那是正常变少
            current_rows=await self.rows_of(table, staging.biz_date) if released else None,
            warehouse=self._warehouse,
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
        """整块换掉那一天。一瞬间完成：读的人要么看到旧的一整天，要么看到新的一整天。"""
        if report.blocked:
            raise ValueError("检查没过，不能换上去")
        await self.swap(staging)

    async def swap(self, staging: Staging) -> None:
        """接手别人换到一半的：检查当时已经过了，还没换上就接着换。"""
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
    ) -> None:
        """和「运行成功」在同一个事务里记，调用方提交。"""
        await ReleaseRepository(session).save(
            table_uuid=table.table_uuid,
            biz_date=biz_date,
            run_uuid=run_uuid,
            rows=rows,
            borrowed_from=borrowed_from,
        )

    async def abandon(self, staging: Staging) -> None:
        await self._warehouse.drop_temp(staging)

    async def rows_of(self, table: TableInfo, biz_date: date) -> int:
        """已经换上去的那一天有多少行。"""
        return await self._warehouse.rows(Slice(table.spec(), biz_date))

    # ───────────────────────────── 数据更新情况

    async def refresh_freshness(self, topic_tables: Sequence[TableInfo]) -> date | None:
        """主题的几张表都换完了，才更新各企业看得到的「数据更新情况」。返回更新到哪天。

        调度每几秒调一次：执行器换完表就挂了也不会漏。没变化就不写。
        """
        ids = [t.table_uuid for t in topic_tables]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            latest = await repo.latest_complete(ids)
            releases = await repo.on(ids, latest) if latest else {}
        if latest is None:
            return None
        now = {
            t.code: (latest, releases[t.table_uuid].released_at)
            for t in topic_tables
            if t.published
        }
        if all(self._shown.get(code) == value for code, value in now.items()):
            return latest
        await self._warehouse.upsert(
            FRESHNESS_TABLE,
            ("table_name", "table_title", "biz_date", "released_at"),
            [
                (
                    t.code,
                    t.title,
                    latest.isoformat(),
                    f"{releases[t.table_uuid].released_at:%Y-%m-%d %H:%M:%S}",
                )
                for t in topic_tables
                if t.published
            ],
        )
        self._shown |= now
        return latest

    async def freshness(self, topic_tables: Sequence[TableInfo]) -> Released:
        ids = [t.table_uuid for t in topic_tables]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            latest = await repo.latest_complete(ids)
            if latest is None:
                return Released(None, None)
            releases = await repo.on(ids, latest)
        return Released(latest, max(r.released_at for r in releases.values()))

    # ───────────────────────────── 发布过没有

    async def get(self, table: TableInfo, biz_date: date) -> Release | None:
        async with self._sessions() as s:
            return await ReleaseRepository(s).get(table.table_uuid, biz_date)

    async def latest_dates(self, tables: Iterable[TableInfo]) -> dict[UUID, date]:
        """每张表最近发布到哪天。"""
        async with self._sessions() as s:
            return await ReleaseRepository(s).latest_dates([t.table_uuid for t in tables])

    async def snapshot_days(self, table: TableInfo) -> dict[date, date]:
        """手上每一天的那份 → 它其实是哪天的样子。借来的，写当初读业务库的那天。"""
        async with self._sessions() as s:
            return await ReleaseRepository(s).snapshot_days(table.table_uuid)

    async def unreleased(
        self, tables: Iterable[TableInfo], first: date, last: date
    ) -> list[tuple[TableInfo, date]]:
        """这几张表在这段日期里哪几天还没发布过。整表一块的只要发布过一次就算。"""
        items = list(tables)
        ids = [t.table_uuid for t in items]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            have = await repo.released_on(ids, first, last)
            ever = await repo.ever_released(ids)
        days = [date.fromordinal(n) for n in range(first.toordinal(), last.toordinal() + 1)]
        out = []
        for t in items:
            if t.span is Span.WHOLE:
                out += [] if t.table_uuid in ever else [(t, first)]
            else:
                out += [(t, d) for d in days if (t.table_uuid, d) not in have]
        return out

    async def results(self, run_uuid: UUID) -> list[CheckRecord]:
        async with self._sessions() as s:
            return await ReleaseRepository(s).results(run_uuid)
