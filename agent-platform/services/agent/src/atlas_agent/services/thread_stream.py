from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator
from uuid import UUID

from atlas_engine.contracts.events import TraceEvent
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NotFound
from ..i18n import t
from ..repositories.event_archive import EventArchive
from ..repositories.thread import ThreadRepository
from ..settings import Settings
from ..stream.gate import StreamGate
from ..stream.relay import EventRelay, event_from_row

__all__ = ["ThreadStream"]


class ThreadStream:
    def __init__(
        self, session: AsyncSession, relay: EventRelay, settings: Settings, gate: StreamGate
    ) -> None:
        self._session = session
        self._threads = ThreadRepository(session)
        self._events = EventArchive(session)
        self._relay = relay
        self._settings = settings
        self._gate = gate

    async def open(self, thread_id: UUID, *, after_seq: int | None) -> AsyncIterator[str]:
        if await self._threads.get(thread_id) is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        slot = self._gate.enter()
        try:
            archived, cursor = await self._archived(thread_id, after_seq)
        except BaseException:
            slot.release()
            raise
        return self._gate.guard(slot, self._frames(thread_id, archived, cursor))

    async def _archived(
        self, thread_id: UUID, after_seq: int | None
    ) -> tuple[list[TraceEvent], int]:
        cursor = (
            after_seq
            if after_seq is not None
            else await self._events.thread_seq_window_floor(
                thread_id, keep=self._settings.sse_thread_replay_events
            )
        )
        archived = [
            event_from_row(
                run_id=row.run_uuid,
                seq=row.seq,
                thread_seq=row.thread_seq,
                ts=row.ts,
                type_=row.type,
                depth=row.depth,
                data=row.data,
            )
            for row in await self._events.archived_thread_events(thread_id, after_seq=cursor)
        ]
        await self._session.close()
        return archived, cursor

    async def _frames(
        self, thread_id: UUID, archived: list[TraceEvent], cursor: int
    ) -> AsyncGenerator[str]:
        for event in archived:
            yield event.to_sse(thread_cursor=True)
            cursor = max(cursor, event.thread_seq)

        block_ms = self._settings.sse_heartbeat_s * 1000
        async for item in self._relay.tail_thread(thread_id, after_seq=cursor, block_ms=block_ms):
            if item is None:
                yield ": ping\n\n"
                continue
            yield item.to_sse(thread_cursor=True)
