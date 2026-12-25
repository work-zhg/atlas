from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import CliSession
from ..db.session import fetch_one


class CliSessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, thread_id: UUID) -> CliSession | None:
        return await fetch_one(self._session, CliSession, CliSession.thread_uuid == thread_id)

    async def remember(self, thread_id: UUID, agent_session_id: str) -> None:
        row = await self._row(thread_id)
        row.agent_session_id = agent_session_id[:128]

    async def save_progress(self, thread_id: UUID, *, instance: str, acked_seq: int) -> None:
        row = await self._row(thread_id)
        row.bridge_instance, row.acked_seq = instance[:64], acked_seq

    async def advance(self, thread_id: UUID, *, acked_seq: int) -> None:
        row = await self.get(thread_id)
        if row is not None:
            row.acked_seq = max(row.acked_seq, acked_seq)

    async def _row(self, thread_id: UUID) -> CliSession:
        row = await self.get(thread_id)
        if row is None:
            row = CliSession(thread_uuid=thread_id)
            self._session.add(row)
        return row
