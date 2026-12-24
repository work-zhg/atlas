"""QueryRecords：记一笔、翻记录、清太久以前的。

★ 先记再查：查询慢、日志库出错，也看得出有人查过；查成了再补上行数。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_opsapi import OperatorStamp
from sqlalchemy import delete, func, select, update

from ..db.session import Sessions
from ..search import LogFilter
from .model import QueryRecord

__all__ = ["QueryRecords", "RecordCleanup"]


class QueryRecords:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, f: LogFilter, stamp: OperatorStamp) -> UUID:
        row = QueryRecord(
            operator_uuid=stamp.operator_uuid,
            operator_name=stamp.operator_name or stamp.who,
            request_id=f.request_id,
            text=f.text,
            service=f.service,
            level=f.level.value if f.level else "",
            range_start=f.start,
            range_end=f.end,
        )
        async with self._sessions() as s, s.begin():
            s.add(row)
        return row.record_uuid

    async def finish(self, record_uuid: UUID, rows: int) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(QueryRecord).where(QueryRecord.record_uuid == record_uuid).values(rows=rows)
            )

    async def page(self, *, offset: int, limit: int) -> tuple[list[QueryRecord], int]:
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(QueryRecord))
            rows = await s.scalars(
                select(QueryRecord).order_by(QueryRecord.id.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0

    async def purge(self, before: datetime) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(delete(QueryRecord).where(QueryRecord.created_at < before))


class RecordCleanup(Job):
    type = "logquery.cleanup"
    description = "删掉太久以前的查询记录"

    def __init__(
        self,
        records: QueryRecords,
        keep_days: Callable[[], int],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._records = records
        self._keep_days = keep_days
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._records.purge(self._clock() - timedelta(days=self._keep_days()))
