from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from .model import RoleSync, SyncedMember

__all__ = ["SyncRepository"]


class SyncRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, project_uuid: UUID) -> RoleSync | None:
        return await self.session.scalar(
            select(RoleSync).where(RoleSync.project_uuid == project_uuid)
        )

    async def members(self, project_uuid: UUID) -> dict[UUID, SyncedMember]:
        rows = await self.session.scalars(
            select(SyncedMember).where(SyncedMember.project_uuid == project_uuid)
        )
        return {m.subject_uid: m for m in rows}

    async def member(self, project_uuid: UUID, subject_uid: UUID) -> SyncedMember | None:
        return await self.session.scalar(
            select(SyncedMember).where(
                SyncedMember.project_uuid == project_uuid, SyncedMember.subject_uid == subject_uid
            )
        )

    async def unsynced(self, project_uuid: UUID, limit: int) -> list[SyncedMember]:
        rows = await self.session.scalars(
            select(SyncedMember)
            .where(
                SyncedMember.project_uuid == project_uuid,
                SyncedMember.wanted.is_distinct_from(SyncedMember.applied),
                SyncedMember.waiting.is_(False),
            )
            .order_by(SyncedMember.id)
            .limit(limit)
        )
        return list(rows)

    async def claim(
        self, column: InstrumentedAttribute[datetime | None], before: datetime, limit: int
    ) -> list[tuple[UUID, UUID]]:
        rows = list(
            await self.session.scalars(
                select(RoleSync)
                .where(or_(column.is_(None), column < before))
                .order_by(column.asc().nulls_first())
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        await self.session.execute(
            update(RoleSync).where(RoleSync.id.in_([r.id for r in rows])).values({column: utcnow()})
        )
        return [(r.project_uuid, r.tenant_uuid) for r in rows]

    async def due(self, now: datetime, limit: int) -> list[tuple[UUID, UUID]]:
        rows = await self.session.execute(
            select(SyncedMember.project_uuid, SyncedMember.tenant_uuid)
            .where(SyncedMember.retry_at <= now)
            .distinct()
            .limit(limit)
        )
        return [(r.project_uuid, r.tenant_uuid) for r in rows]

    async def drop_members(self, ids: Collection[int]) -> None:
        await self.session.execute(delete(SyncedMember).where(SyncedMember.id.in_(list(ids))))

    async def forget(self, project_uuid: UUID) -> None:
        await self.session.execute(
            delete(SyncedMember).where(SyncedMember.project_uuid == project_uuid)
        )
        await self.session.execute(delete(RoleSync).where(RoleSync.project_uuid == project_uuid))
