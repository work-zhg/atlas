from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import TenantScope
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .model import ConversationChange, ConversationProject

__all__ = ["ConversationRepository"]


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def prepare(self, thread: UUID, project: UUID, head: str | None, now: datetime) -> None:
        new = insert(ConversationProject).values(
            tenant_uuid=TenantScope.require(),
            thread_uuid=thread,
            project_uuid=project,
            seen_commit=head,
            prepared_at=now,
            updated_at=now,
        )
        await self.session.execute(
            new.on_conflict_do_update(
                index_elements=[ConversationProject.thread_uuid, ConversationProject.project_uuid],
                set_={"prepared_at": new.excluded.prepared_at, "updated_at": now},
            )
        )

    async def projects(self, thread: UUID) -> list[ConversationProject]:
        rows = await self.session.scalars(
            select(ConversationProject)
            .where(ConversationProject.thread_uuid == thread)
            .order_by(ConversationProject.prepared_at.desc(), ConversationProject.id.desc())
        )
        return list(rows)

    async def seen(self, thread: UUID, project: UUID, commit: str) -> None:
        await self.session.execute(
            update(ConversationProject)
            .where(
                ConversationProject.thread_uuid == thread,
                ConversationProject.project_uuid == project,
            )
            .values(seen_commit=commit)
        )

    async def known(self, thread: UUID, project: UUID) -> list[ConversationChange]:
        rows = await self.session.scalars(
            select(ConversationChange).where(
                ConversationChange.thread_uuid == thread,
                ConversationChange.project_uuid == project,
            )
        )
        return list(rows)

    async def add(self, changes: Sequence[dict[str, Any]]) -> None:
        if not changes:
            return
        now, tenant = utcnow(), TenantScope.require()
        rows = [{**c, "tenant_uuid": tenant, "updated_at": now} for c in changes]
        await self.session.execute(
            insert(ConversationChange)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=[
                    ConversationChange.thread_uuid,
                    ConversationChange.project_uuid,
                    ConversationChange.commit_id,
                ]
            )
        )

    async def latest(self, thread: UUID, limit: int) -> list[ConversationChange]:
        rows = await self.session.scalars(
            select(ConversationChange)
            .where(ConversationChange.thread_uuid == thread)
            .order_by(ConversationChange.at.desc(), ConversationChange.id.desc())
            .limit(limit)
        )
        return list(rows)[::-1]

    async def forget(self, projects: Collection[UUID]) -> None:
        for table in (ConversationChange, ConversationProject):
            await self.session.execute(delete(table).where(table.project_uuid.in_(list(projects))))
