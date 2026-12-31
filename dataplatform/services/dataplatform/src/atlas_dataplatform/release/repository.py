from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from uuid import UUID

from atlas_base import dump_text, utcnow, uuid7
from sqlalchemy import delete, func, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from .checks import CheckResult
from .model import CheckRecord, Release

__all__ = ["ReleaseRepository"]


class ReleaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(
        self,
        *,
        table_uuid: UUID,
        biz_date: date,
        run_uuid: UUID,
        rows: int,
        borrowed_from: date | None,
        data_until: datetime,
        settled: bool,
        source_mark: str | None,
    ) -> None:
        now = utcnow()
        values = {
            "run_uuid": run_uuid,
            "rows": rows,
            "borrowed_from": borrowed_from,
            "data_until": data_until,
            "settled": settled,
            "source_mark": source_mark,
            "released_at": now,
            "updated_at": now,
        }
        await self.session.execute(
            upsert(Release)
            .values(
                release_uuid=uuid7(),
                table_uuid=table_uuid,
                biz_date=biz_date,
                created_at=now,
                **values,
            )
            .on_conflict_do_update(
                index_elements=[Release.table_uuid, Release.biz_date], set_=values
            )
        )

    async def save_results(
        self, run_uuid: UUID, attempt_no: int, results: Sequence[CheckResult]
    ) -> None:
        now = utcnow()
        await self.session.execute(
            insert(CheckRecord),
            [
                {
                    "check_uuid": uuid7(),
                    "run_uuid": run_uuid,
                    "attempt_no": attempt_no,
                    "code": r.code,
                    "level": r.level.value,
                    "passed": r.passed,
                    "expected": r.expected,
                    "actual": r.actual,
                    "message": r.message,
                    "message_text": dump_text(r.message),
                    "created_at": now,
                    "updated_at": now,
                }
                for r in results
            ],
        )

    async def results(self, run_uuid: UUID) -> list[CheckRecord]:
        return list(
            await self.session.scalars(
                select(CheckRecord).where(CheckRecord.run_uuid == run_uuid).order_by(CheckRecord.id)
            )
        )

    async def get(self, table_uuid: UUID, biz_date: date) -> Release | None:
        return await self.session.scalar(
            select(Release).where(Release.table_uuid == table_uuid, Release.biz_date == biz_date)
        )

    async def dates(self, table_uuid: UUID) -> list[date]:
        return list(
            await self.session.scalars(
                select(Release.biz_date)
                .where(Release.table_uuid == table_uuid)
                .order_by(Release.biz_date)
            )
        )

    async def snapshot_days(self, table_uuid: UUID) -> dict[date, date]:
        rows = await self.session.execute(
            select(Release.biz_date, func.coalesce(Release.borrowed_from, Release.biz_date))
            .where(Release.table_uuid == table_uuid)
            .order_by(Release.biz_date)
        )
        return {day: real for day, real in rows}

    async def latest_dates(self, table_uuids: Iterable[UUID]) -> dict[UUID, date]:
        rows = await self.session.execute(
            select(Release.table_uuid, func.max(Release.biz_date))
            .where(Release.table_uuid.in_(list(table_uuids)))
            .group_by(Release.table_uuid)
        )
        return {t: d for t, d in rows}

    async def recent_rows(self, table_uuid: UUID, before: date, days: int) -> list[int]:
        return list(
            await self.session.scalars(
                select(Release.rows)
                .where(Release.table_uuid == table_uuid, Release.biz_date < before)
                .order_by(Release.biz_date.desc())
                .limit(days)
            )
        )

    async def released_on(
        self, table_uuids: Iterable[UUID], first: date, last: date, *, settled: bool
    ) -> set[tuple[UUID, date]]:
        stmt = select(Release.table_uuid, Release.biz_date).where(
            Release.table_uuid.in_(list(table_uuids)), Release.biz_date.between(first, last)
        )
        if settled:
            stmt = stmt.where(Release.settled)
        return {(t, d) for t, d in await self.session.execute(stmt)}

    async def ever_released(self, table_uuids: Iterable[UUID]) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(Release.table_uuid)
                .where(Release.table_uuid.in_(list(table_uuids)))
                .distinct()
            )
        )

    async def latest_complete(self, table_uuids: Sequence[UUID], *, settled: bool) -> date | None:
        stmt = select(Release.biz_date).where(Release.table_uuid.in_(table_uuids))
        if settled:
            stmt = stmt.where(Release.settled)
        return await self.session.scalar(
            stmt.group_by(Release.biz_date)
            .having(func.count() == len(table_uuids))
            .order_by(Release.biz_date.desc())
            .limit(1)
        )

    async def on(self, table_uuids: Sequence[UUID], biz_date: date) -> dict[UUID, Release]:
        rows = await self.session.scalars(
            select(Release).where(Release.table_uuid.in_(table_uuids), Release.biz_date == biz_date)
        )
        return {r.table_uuid: r for r in rows}

    async def forget_results(self, run_uuids: Sequence[UUID]) -> None:
        await self.session.execute(delete(CheckRecord).where(CheckRecord.run_uuid.in_(run_uuids)))

    async def forget(self, table_uuid: UUID, dates: Sequence[date]) -> None:
        await self.session.execute(
            delete(Release).where(Release.table_uuid == table_uuid, Release.biz_date.in_(dates))
        )
