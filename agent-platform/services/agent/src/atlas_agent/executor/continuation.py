from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from uuid import UUID

from atlas_base import utcnow
from atlas_engine.contracts.calls import CallRecord
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..approval import ApprovalService
from ..db.models import Run, Thread
from ..redisx import shared_events_redis
from ..repositories.call import CallRepository
from ..repositories.cli_session import CliSessionRepository
from ..repositories.continuation import ContinuationQueries
from ..repositories.event_archive import EventArchive
from ..repositories.run import SUSPENDED_STATUSES, RunRepository
from ..repositories.run_queue import Candidate, RunQueue
from ..repositories.run_record import RunRecordRepository
from ..repositories.thread import ThreadRepository
from ..services.subagent import SubAgentResult
from ..settings import Settings
from ..stream.relay import EventRelay, event_from_row
from .closing import RunLeftovers
from .loading import tokens_by_reason, waits_of
from .segment_data import Segment

__all__ = ["CancelSettlement", "Continuation", "Readiness", "Recovery", "TakeoverRecovery"]

logger = logging.getLogger(__name__)


class Readiness(StrEnum):
    NOT_YET = "not_yet"
    PARTLY = "partly"
    FULLY = "fully"


@dataclass(frozen=True)
class Recovery:
    event: TraceEvent
    published: tuple[TraceEvent, ...] = ()

    def apply(self, segment: Segment) -> Segment:
        return replace(segment, start_seq=self.event.seq, published=self.published)


class WaitBarrier:
    async def readiness(self, session: AsyncSession, run: Run) -> Readiness:
        if not run.waiting_on:
            return Readiness.NOT_YET
        calls = await CallRepository(session).of_run(run.run_uuid)
        waits = waits_of(run, calls)
        tokens = tokens_by_reason(waits)
        if unknown := tokens.keys() - {"approval", "subagent"}:
            logger.warning("run %s 的 waiting_on 里有未知 reason：%r", run.run_uuid, unknown)
            return Readiness.NOT_YET
        outcomes = await ApprovalService(session).results(tokens.get("approval", []))
        undecided = {token for token, outcome in outcomes.items() if outcome["status"] == "pending"}
        children = tokens.get("subagent", [])
        if not undecided and len(await SubAgentResult.of(session, children)) == len(set(children)):
            return Readiness.FULLY
        pending = {
            call_id for call_id, wait in waits.items() if str(wait.get("token")) in undecided
        }
        decided = {
            call_id for call_id, wait in waits.items() if wait.get("reason") == "approval"
        } - pending
        return Readiness.PARTLY if _can_move(calls, decided, pending) else Readiness.NOT_YET


def _can_move(calls: list[CallRecord], decided: set[str], pending: set[str]) -> bool:
    for record in sorted(calls, key=lambda record: record.call.position):
        if record.call.id in decided:
            return True
        if record.changes and record.call.id in pending:
            return False
    return False


class TakeoverRecovery:
    def __init__(self, instance: str) -> None:
        self._instance = instance

    async def recover(
        self,
        session: AsyncSession,
        run: Run,
        thread: Thread,
        relay: EventRelay,
        takeover: str,
        *,
        still_running: bool = False,
    ) -> Recovery:
        archive = EventArchive(session)
        stream_thread_id = thread.stream_thread_id
        lost = await relay.run_events_after(stream_thread_id, run.run_uuid, after_seq=run.last_seq)
        top = max([run.last_seq, *(e.seq for e in lost)])
        await RunRecordRepository(session).checkpoint(
            run.run_uuid,
            owner=self._instance,
            last_seq=top,
            progressed=still_running and bool(lost),
        )
        archived = await archive.archived_thread_seqs(run.run_uuid, [e.thread_seq for e in lost])
        await archive.archive_events(
            [e for e in lost if e.thread_seq not in archived], thread_id=stream_thread_id
        )
        published: tuple[TraceEvent, ...] = ()
        if still_running:
            published = await self._published(archive, run.run_uuid)
            await CliSessionRepository(session).advance(
                thread.thread_uuid, acked_seq=self.received_upto(lost)
            )
        base_depth = run.depth
        redone = Unfinished.of([] if still_running else lost, base_depth)
        event = EventFactory(run.run_uuid, utcnow, start_seq=top, base_depth=base_depth).make(
            EventType.RUN_RESUMED,
            {
                "reason": takeover,
                "discard_chars": redone.chars,
                "discard_thinking": redone.thinking,
                "discard_calls": redone.calls,
                "takeovers": run.takeovers,
            },
        )
        return Recovery(event=event, published=published)

    @staticmethod
    async def _published(archive: EventArchive, run_id: UUID) -> tuple[TraceEvent, ...]:
        events = tuple(
            event_from_row(
                run_id=row.run_uuid,
                seq=row.seq,
                thread_seq=row.thread_seq,
                ts=row.ts,
                type_=row.type,
                depth=row.depth,
                data=row.data,
            )
            for row in await archive.archived_since_start(run_id)
        )
        return () if any(e.ends_segment for e in events) else events

    @staticmethod
    def received_upto(events: Iterable[TraceEvent]) -> int:
        return max((e.source_seq or 0 for e in events), default=0)


@dataclass
class Unfinished:
    chars: int = 0
    blocks: set[int] = field(default_factory=set)
    calls: list[str] = field(default_factory=list)

    @property
    def thinking(self) -> int:
        return len(self.blocks)

    @classmethod
    def of(cls, lost: Iterable[TraceEvent], depth: int) -> Unfinished:
        found = cls()
        for event in lost:
            if event.depth == depth:
                found._note(event)
        return found

    def _note(self, event: TraceEvent) -> None:
        data = event.data
        match event.type:
            case EventType.MESSAGE_DELTA:
                self.chars += len(str(data.get("text") or ""))
            case EventType.THINKING_DELTA | EventType.THINKING_COMPLETED:
                self.blocks.add(int(data.get("block") or 0))
            case EventType.MESSAGE_RETRACTED:
                self.chars = 0
                kept_to = int(data.get("thinking_from") or 0)
                self.blocks = {block for block in self.blocks if block < kept_to}
            case EventType.TOOL_STARTED:
                self.calls.append(str(data.get("call_id") or ""))
            case EventType.SUBAGENT_STARTED:
                self.calls.append(str(data.get("subagent_run_id") or ""))


class CancelSettlement:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings

    async def settle(self, run_id: UUID) -> None:
        relay = EventRelay(shared_events_redis(), ttl_s=self._settings.run_events_ttl_s)
        async with self._sessionmaker() as session:
            run = await RunRecordRepository(session).lock_unclaimed(run_id)
            if run is None:
                return
            thread = await ThreadRepository(session).by_id(run.thread_uuid)
            if thread is None:
                return
            stream_thread_id = thread.stream_thread_id
            archive = EventArchive(session)

            event = EventFactory(
                run_id,
                utcnow,
                start_seq=run.last_seq,
                base_depth=run.depth,
            ).make(EventType.RUN_CANCELLED, {"partial_text_len": 0})
            event = event.stamped(
                await relay.next_thread_seq(
                    stream_thread_id,
                    floor=await archive.thread_seq_floor(stream_thread_id),
                )
            )
            waits = dict(run.waiting_on or {})
            await RunRecordRepository(session).finish(
                run_id,
                status="cancelled",
                last_seq=event.seq,
                usage={},
            )
            await RunLeftovers.clear(session, run_id, thread.thread_uuid, broke=False, waits=waits)
            await archive.archive_events([event], thread_id=stream_thread_id)
            await session.commit()
            thread_id = run.thread_uuid

        await relay.emit(event, thread_id=stream_thread_id)
        with contextlib.suppress(Exception):
            await relay.clear_cancel(run_id)
            await relay.release_thread_lock(thread_id, owner=run_id)


class Continuation:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        instance: str,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._barrier = WaitBarrier()
        self.takeover = TakeoverRecovery(instance)
        self.cancellation = CancelSettlement(sessionmaker, settings)

    async def readiness(self, run_id: UUID) -> Readiness:
        async with self._sessionmaker() as session:
            return await self._readiness(session, run_id)

    async def _readiness(self, session: AsyncSession, run_id: UUID) -> Readiness:
        run = await RunRepository(session).get(run_id)
        if run is None or run.status not in SUSPENDED_STATUSES:
            return Readiness.NOT_YET
        return await self._barrier.readiness(session, run)

    async def resume_if_ready(self, run_id: UUID) -> bool:
        async with self._sessionmaker() as session:
            if await self._readiness(session, run_id) is Readiness.NOT_YET:
                return False
            if not await RunQueue(session).requeue(run_id):
                return False
            await session.commit()

        if await self.settle_if_cancelled(run_id):
            return False

        logger.info("run %s 等的有结果了，续跑", run_id)
        return True

    async def settle_if_cancelled(self, run_id: UUID) -> bool:
        if not await self.cancel_requested(run_id):
            return False
        logger.info("run %s 在等待期间被取消，不再续跑", run_id)
        await self.cancellation.settle(run_id)
        return True

    async def suspended_candidates(self, *, after_id: int, limit: int) -> list[Candidate]:
        async with self._sessionmaker() as session:
            return await ContinuationQueries(session).suspended_candidates(
                after_id=after_id, limit=limit
            )

    async def cancel_requested(self, run_id: UUID) -> bool:
        return await EventRelay(shared_events_redis()).is_cancelled(run_id)
