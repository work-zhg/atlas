from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import affected
from sqlalchemy import case, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from .model import (
    Backfill,
    BackfillStatus,
    BackfillTask,
    Batch,
    BatchKind,
    BatchStatus,
    LiveRounds,
)

__all__ = ["BatchRepository"]


class BatchRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def insert(
        self,
        biz_date: date,
        kind: BatchKind,
        *,
        backfill_uuid: UUID | None = None,
        now: datetime | None = None,
    ) -> UUID | None:
        now = now or utcnow()
        return await self.session.scalar(
            upsert(Batch)
            .values(
                batch_uuid=uuid7(),
                biz_date=biz_date,
                kind=kind.value,
                backfill_uuid=backfill_uuid,
                priority=kind.priority,
                status=BatchStatus.RUNNING.value,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing()
            .returning(Batch.batch_uuid)
        )

    async def last_daily(self) -> date | None:
        return await self.session.scalar(
            select(func.max(Batch.biz_date)).where(Batch.kind == BatchKind.DAILY.value)
        )

    async def first_daily(self) -> Batch | None:
        return await self.session.scalar(
            select(Batch).where(Batch.kind == BatchKind.DAILY.value).order_by(Batch.id).limit(1)
        )

    async def live_rounds(self, dates: Sequence[date]) -> dict[date, LiveRounds]:
        rows = await self.session.execute(
            select(
                Batch.biz_date,
                func.max(Batch.created_at),
                func.count().filter(Batch.status == BatchStatus.RUNNING.value),
            )
            .where(Batch.kind == BatchKind.LIVE.value, Batch.biz_date.in_(dates))
            .group_by(Batch.biz_date)
        )
        return {day: LiveRounds(last, running > 0) for day, last, running in rows}

    async def first_live(self) -> Batch | None:
        return await self.session.scalar(
            select(Batch).where(Batch.kind == BatchKind.LIVE.value).order_by(Batch.id).limit(1)
        )

    async def running(self, kind: BatchKind, biz_date: date | None = None) -> list[UUID]:
        stmt = select(Batch.batch_uuid).where(
            Batch.kind == kind.value, Batch.status == BatchStatus.RUNNING.value
        )
        if biz_date is not None:
            stmt = stmt.where(Batch.biz_date == biz_date)
        return [*await self.session.scalars(stmt)]

    async def old_live(self, before: datetime, limit: int) -> list[UUID]:
        rows = await self.session.scalars(
            select(Batch.batch_uuid)
            .where(
                Batch.kind == BatchKind.LIVE.value,
                Batch.status != BatchStatus.RUNNING.value,
                Batch.created_at < before,
            )
            .order_by(Batch.id)
            .limit(limit)
        )
        return [*rows]

    async def drop(self, batch_uuids: Sequence[UUID]) -> None:
        await self.session.execute(delete(Batch).where(Batch.batch_uuid.in_(batch_uuids)))

    async def in_status(self, status: BatchStatus) -> list[Batch]:
        rows = await self.session.scalars(
            select(Batch).where(Batch.status == status.value).order_by(Batch.id)
        )
        return [*rows]

    async def reopen(self, batch_uuid: UUID) -> None:
        now = utcnow()
        await self.session.execute(
            update(Batch)
            .where(Batch.batch_uuid == batch_uuid)
            .values(
                status=BatchStatus.RUNNING.value,
                reopened_at=case((Batch.finished_at.is_not(None), now), else_=Batch.reopened_at),
                finished_at=None,
                updated_at=now,
            )
        )

    async def resettle(self, batch_uuids: Sequence[UUID]) -> None:
        await self.session.execute(
            update(Batch)
            .where(Batch.batch_uuid.in_(batch_uuids))
            .values(status=BatchStatus.RUNNING.value, finished_at=None, updated_at=utcnow())
        )

    async def to_recount(self) -> list[Batch]:
        latest = select(func.max(Batch.biz_date)).where(Batch.kind == BatchKind.DAILY.value)
        rows = await self.session.scalars(
            select(Batch)
            .where(
                Batch.kind == BatchKind.DAILY.value,
                Batch.status == BatchStatus.DONE.value,
                Batch.recounted_at.is_(None),
                Batch.biz_date < latest.scalar_subquery(),
            )
            .order_by(Batch.biz_date)
        )
        return [*rows]

    async def recounted(self, batch_uuid: UUID) -> bool:
        result = await self.session.execute(
            update(Batch)
            .where(Batch.batch_uuid == batch_uuid, Batch.recounted_at.is_(None))
            .values(recounted_at=utcnow(), updated_at=utcnow())
        )
        return affected(result) == 1

    async def get(self, batch_uuid: UUID, *, lock: bool = False) -> Batch | None:
        stmt = select(Batch).where(Batch.batch_uuid == batch_uuid)
        return await self.session.scalar(stmt.with_for_update() if lock else stmt)

    async def page(
        self, kinds: Sequence[BatchKind], *, offset: int, limit: int
    ) -> tuple[list[Batch], int]:
        where = [Batch.kind.in_([k.value for k in kinds])] if kinds else []
        total = await self.session.scalar(select(func.count()).select_from(Batch).where(*where))
        rows = await self.session.scalars(
            select(Batch)
            .where(*where)
            .order_by(Batch.biz_date.desc(), Batch.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return [*rows], total or 0

    async def add_backfill(self, backfill: Backfill, tasks: Iterable[UUID]) -> None:
        self.session.add(backfill)
        now = utcnow()
        await self.session.execute(
            insert(BackfillTask),
            [
                {
                    "backfill_uuid": backfill.backfill_uuid,
                    "task_uuid": t,
                    "created_at": now,
                    "updated_at": now,
                }
                for t in tasks
            ],
        )

    async def running_backfills(self) -> list[Backfill]:
        rows = await self.session.scalars(
            select(Backfill)
            .where(Backfill.status == BackfillStatus.RUNNING.value)
            .order_by(Backfill.id)
        )
        return [*rows]

    async def backfill(self, backfill_uuid: UUID, *, lock: bool = False) -> Backfill | None:
        stmt = select(Backfill).where(Backfill.backfill_uuid == backfill_uuid)
        return await self.session.scalar(stmt.with_for_update() if lock else stmt)

    async def backfills(self, *, offset: int, limit: int) -> tuple[list[Backfill], int]:
        total = await self.session.scalar(select(func.count()).select_from(Backfill))
        rows = await self.session.scalars(
            select(Backfill).order_by(Backfill.id.desc()).offset(offset).limit(limit)
        )
        return [*rows], total or 0

    async def backfill_tasks(self, backfill_uuids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        rows = await self.session.execute(
            select(BackfillTask.backfill_uuid, BackfillTask.task_uuid)
            .where(BackfillTask.backfill_uuid.in_(backfill_uuids))
            .order_by(BackfillTask.id)
        )
        out: dict[UUID, list[UUID]] = {}
        for b, t in rows:
            out.setdefault(b, []).append(t)
        return out

    async def batches_of(self, backfill_uuid: UUID) -> list[Batch]:
        rows = await self.session.scalars(
            select(Batch).where(Batch.backfill_uuid == backfill_uuid).order_by(Batch.biz_date)
        )
        return [*rows]

    async def unfinished_backfills(self, backfill_uuids: Sequence[UUID]) -> set[UUID]:
        rows = await self.session.scalars(
            select(Batch.backfill_uuid)
            .where(
                Batch.backfill_uuid.in_(backfill_uuids),
                Batch.status != BatchStatus.DONE.value,
            )
            .distinct()
        )
        return {u for u in rows if u is not None}

    async def step(self, backfill: Backfill) -> None:
        assert backfill.next_date is not None
        after = backfill.next_date + timedelta(days=1)
        backfill.next_date = after if after <= backfill.date_to else None
