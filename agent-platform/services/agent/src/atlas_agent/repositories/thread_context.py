from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ThreadContext
from ..db.session import fetch_one


class ThreadContextRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, thread_id: UUID) -> ThreadContext | None:
        return await fetch_one(self._session, ThreadContext, ThreadContext.thread_uuid == thread_id)

    async def compact_counts(self, thread_ids: list[UUID]) -> dict[UUID, int]:
        if not thread_ids:
            return {}
        rows = await self._session.execute(
            select(ThreadContext.thread_uuid, ThreadContext.compact_count).where(
                ThreadContext.thread_uuid.in_(thread_ids)
            )
        )
        return {thread_id: count for thread_id, count in rows.all()}

    async def save_summary(self, thread_id: UUID, *, summary: str, upto: datetime) -> None:
        (await self._row(thread_id)).record_compaction(summary, upto)

    async def record_failure(self, thread_id: UUID, failures: int) -> None:
        (await self._row(thread_id)).record_failure(failures)

    async def save_loaded(self, thread_id: UUID, loaded: dict[str, Any]) -> None:
        (await self._row(thread_id)).loaded = loaded

    async def _row(self, thread_id: UUID) -> ThreadContext:
        row = await self.get(thread_id)
        if row is None:
            row = ThreadContext(thread_uuid=thread_id, compact_count=0, failure_count=0)
            self._session.add(row)
        return row
