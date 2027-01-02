from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any
from uuid import UUID

from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.journal import Change, Committed
from atlas_engine.contracts.ledger import REWRITE_COMPACT, Entry
from sqlalchemy import exc as sa_exc
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Message, Run, Thread
from ..repositories.call import CallRepository
from ..repositories.carried_state import CarriedStateRepository
from ..repositories.event_archive import EventArchive
from ..repositories.ledger import LedgerRepository, entry_of
from ..repositories.pending_input import PendingInputRepository
from ..repositories.run_record import RunRecordRepository
from ..repositories.thread_context import ThreadContextRepository
from ..stream.relay import EventRelay

__all__ = ["EventPipeline", "SegmentJournal", "shown_input", "take_inputs", "until_written"]

logger = logging.getLogger(__name__)

_FIRST_WAIT_S = 0.5
_LONGEST_WAIT_S = 5.0


class EventPipeline:
    def __init__(
        self, relay: EventRelay, *, stream_thread_id: UUID, seq_floor: int, last_seq: int
    ) -> None:
        self._relay = relay
        self.stream_thread_id = stream_thread_id
        self._floor = seq_floor
        self.unarchived: list[TraceEvent] = []
        self.last_seq = last_seq
        self.end: TraceEvent | None = None

    async def accept(self, event: TraceEvent) -> TraceEvent:
        published = await self._relay.publish(
            event, thread_id=self.stream_thread_id, floor=self._floor
        )
        self.unarchived.append(published)
        self.last_seq = event.seq
        return published

    async def hold_end(self, event: TraceEvent) -> None:
        seq = await self._relay.next_thread_seq(self.stream_thread_id, floor=self._floor)
        self.end = event.stamped(seq)
        self.last_seq = self.end.seq

    async def release_end(self) -> None:
        if self.end is not None:
            await self._relay.emit(self.end, thread_id=self.stream_thread_id)
            self.end = None

    def archived(self, count: int) -> None:
        del self.unarchived[:count]


class SegmentJournal:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        events: EventPipeline,
        *,
        instance: str,
        run_id: UUID,
        thread_id: UUID,
        seq: int,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._events = events
        self._instance = instance
        self._run_id = run_id
        self._thread_id = thread_id
        self._seq = seq
        self._loaded: dict[str, Any] | None = None

    def observe(self, event: TraceEvent) -> None:
        if event.type is EventType.STAGE_COMPLETED and event.data.get("loaded") is not None:
            self._loaded = dict(event.data["loaded"])

    async def commit(self, change: Change) -> Committed:
        async def write(again: bool) -> Committed:
            return await self._commit(change, again=again)

        return await until_written(write, what=f"run {self._run_id} 的账本")

    async def _commit(self, change: Change, *, again: bool) -> Committed:
        events = list(self._events.unarchived)
        last_seq = events[-1].seq if events else self._events.last_seq
        loaded = self._loaded
        async with self._sessionmaker() as session:
            await RunRecordRepository(session).checkpoint(
                self._run_id,
                owner=self._instance,
                last_seq=last_seq,
                progressed=bool(change.entries or change.opened or change.finished),
            )
            kept = await self._kept(session) if again else []
            if kept:
                own, taken = kept[: len(change.entries)], kept[len(change.entries) :]
            else:
                own, taken = await self._write(session, change)
            if loaded is not None:
                await ThreadContextRepository(session).save_loaded(self._thread_id, loaded)
            archive = EventArchive(session)
            await archive.archive_events(
                await self._missing(archive, events) if again else events,
                thread_id=self._events.stream_thread_id,
            )
            await session.commit()
        self._events.archived(len(events))
        if self._loaded is loaded:
            self._loaded = None
        rows = [*own, *taken]
        self._seq = rows[-1].seq if rows else self._seq
        return Committed(
            seqs=tuple(row.seq for row in own),
            inputs=tuple(entry_of(row) for row in taken),
            taken=tuple(shown_input(row) for row in taken),
        )

    async def _write(
        self, session: AsyncSession, change: Change
    ) -> tuple[list[Message], list[Message]]:
        calls = CallRepository(session)
        own = await LedgerRepository(session).append(
            self._thread_id, change.entries, run_id=self._run_id
        )
        await calls.open(self._run_id, self._thread_id, change.opened)
        await calls.progress(self._run_id, change.started, change.finished)
        await calls.settle(self._run_id, change.settled)
        await CarriedStateRepository(session).save(self._run_id, change.state)
        if mode := change.state.get("approval_mode"):
            await self._switch_mode(session, str(mode))
        context = ThreadContextRepository(session)
        if change.opening is not None:
            await context.save_opening(self._thread_id, change.opening)
        if (upto := _compacted_to(change.entries)) is not None:
            await context.compacted(self._thread_id, upto)
        taken = (
            await take_inputs(session, self._thread_id, self._run_id) if change.take_inputs else []
        )
        return own, taken

    async def _kept(self, session: AsyncSession) -> list[Message]:
        return await LedgerRepository(session).rows(self._thread_id, after=self._seq)

    async def _missing(self, archive: EventArchive, events: list[TraceEvent]) -> list[TraceEvent]:
        known = await archive.archived_thread_seqs(self._run_id, [e.thread_seq for e in events])
        return [event for event in events if event.thread_seq not in known]

    async def _switch_mode(self, session: AsyncSession, mode: str) -> None:
        await session.execute(
            update(Run).where(Run.run_uuid == self._run_id).values(approval_mode=mode)
        )
        await session.execute(
            update(Thread).where(Thread.thread_uuid == self._thread_id).values(approval_mode=mode)
        )


async def until_written[T](write: Callable[[bool], Awaitable[T]], *, what: str) -> T:
    wait_s = _FIRST_WAIT_S
    again = False
    # 逐次：库断了就停在原地等它恢复，看守到期由续租那边叫停
    while True:
        try:
            return await write(again)
        except Exception as error:
            if not _unreachable(error):
                raise
            logger.warning("%s写不进库，%.1f 秒后再写：%s", what, wait_s, error)
        await asyncio.sleep(wait_s)
        again, wait_s = True, min(wait_s * 2, _LONGEST_WAIT_S)


async def take_inputs(session: AsyncSession, thread_id: UUID, run_id: UUID) -> list[Message]:
    waiting = await PendingInputRepository(session).take(run_id)
    return await LedgerRepository(session).append(
        thread_id,
        [Entry(EntryKind.USER, item.content) for item in waiting],
        run_id=run_id,
        ids=[item.input_uuid for item in waiting],
    )


def shown_input(row: Message) -> dict[str, Any]:
    return {"id": str(row.message_uuid), "content": row.content}


def _compacted_to(entries: Sequence[Entry]) -> int | None:
    found = [
        int(block["to"])
        for entry in entries
        if entry.kind is EntryKind.REWRITE
        for block in entry.content
        if block.get("type") == REWRITE_COMPACT
    ]
    return max(found) if found else None


def _unreachable(error: BaseException) -> bool:
    if isinstance(error, sa_exc.InterfaceError | sa_exc.OperationalError | sa_exc.TimeoutError):
        return True
    if isinstance(error, sa_exc.DBAPIError):
        return error.connection_invalidated
    return isinstance(error, OSError)
