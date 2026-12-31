from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.messages import dangling_calls, unknown_results
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.executor.segment_data import Segment

from ..approval import ApprovalService
from ..db.models import Run, Thread
from ..redisx import shared_events_redis
from ..repositories.cli_session import CliSessionRepository
from ..repositories.continuation import ContinuationQueries
from ..repositories.event_archive import EventArchive
from ..repositories.run import SUSPENDED_STATUSES, RunRepository
from ..repositories.run_queue import Candidate, RunQueue
from ..repositories.run_record import RunRecordRepository
from ..repositories.thread import ThreadRepository
from ..repositories.thread_context import ThreadContextRepository
from ..settings import Settings
from ..stream.relay import EventRelay, event_from_row

logger = logging.getLogger(__name__)

_DELTAS = frozenset(
    {EventType.MESSAGE_DELTA, EventType.THINKING_DELTA, EventType.THINKING_COMPLETED}
)


class DanglingCallPolicy:
    def __init__(self, is_resumable: Callable[[str], bool] = TOOL_REGISTRY.resumable) -> None:
        self._resumable = is_resumable

    def resolve(self, tool_name: str) -> Literal["replay", "unknown"]:
        return "replay" if self._resumable(tool_name) else "unknown"


@dataclass(frozen=True)
class Recovery:
    event: TraceEvent
    replays: tuple[str, ...] = ()
    published: tuple[TraceEvent, ...] = ()

    def apply(self, segment: Segment) -> Segment:
        waits = dict(segment.waiting_on)
        decisions = dict(segment.decisions)
        for call_id in self.replays:
            if call_id not in waits:
                waits[call_id] = {"reason": "replay", "token": call_id}
                decisions[call_id] = {"status": "replay"}
        return replace(
            segment,
            start_seq=self.event.seq,
            waiting_on=waits,
            decisions=decisions,
            published=self.published,
        )


class WaitBarrier:
    async def settled(self, session: AsyncSession, run: Run) -> bool:
        waits = run.waiting_on if isinstance(run.waiting_on, dict) else {}
        if not waits:
            return False

        tokens: dict[Any, list[str]] = {}
        for wait in waits.values():
            item = wait or {}
            tokens.setdefault(item.get("reason"), []).append(str(item.get("token") or ""))
        if unknown := tokens.keys() - {"approval", "subagent", "replay"}:
            logger.warning("run %s 的 waiting_on 里有未知 reason：%r", run.run_uuid, unknown)
            return False
        if waiting := tokens.get("approval"):
            results = await ApprovalService(session).results(waiting)
            if any(r["status"] == "pending" for r in results.values()):
                return False
        if "subagent" in tokens:
            return not await ContinuationQueries(session).has_unfinished_children(run.run_uuid)
        return True


class TakeoverRecovery:
    def __init__(self, instance: str) -> None:
        self._instance = instance
        self._dangling = DanglingCallPolicy()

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
            run.run_uuid, owner=self._instance, last_seq=top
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
        context = await ThreadContextRepository(session).get(thread.thread_uuid)
        rows = await RunRepository(session).history(
            thread.thread_uuid, after=context.summary_upto if context is not None else None
        )
        replays: list[str] = []
        unknown: list[str] = []
        for call_id, name in dangling_calls(rows):
            (replays if self._dangling.resolve(name) == "replay" else unknown).append(call_id)
        if unknown:
            await ThreadRepository(session).add_messages(
                thread_id=thread.thread_uuid,
                messages=[unknown_results(unknown)],
                run_id=run.run_uuid,
            )
            logger.warning("run %s 接管：%d 个工具调用结果未知", run.run_uuid, len(unknown))
        if replays:
            logger.info("run %s 接管：%d 个工具调用用同一个调用重放", run.run_uuid, len(replays))
        base_depth = run.depth
        redone = [] if still_running else lost
        event = EventFactory(run.run_uuid, utcnow, start_seq=top, base_depth=base_depth).make(
            EventType.RUN_RESUMED,
            {
                "reason": takeover,
                "discard_chars": self.discarded_chars(redone, base_depth),
                "discard_thinking": self.discarded_thinking(redone, base_depth),
                "takeovers": run.takeovers,
            },
        )
        return Recovery(event=event, replays=tuple(replays), published=published)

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

    @staticmethod
    def discarded_chars(events: list[TraceEvent], depth: int) -> int:
        chars = 0
        for event in events:
            if event.type not in _DELTAS:
                chars = 0
            elif event.type is EventType.MESSAGE_DELTA and event.depth == depth:
                chars += len(str(event.data.get("text") or ""))
        return chars

    @staticmethod
    def discarded_thinking(events: list[TraceEvent], depth: int) -> int:
        blocks: set[Any] = set()
        for event in events:
            if event.type not in _DELTAS:
                blocks = set()
            elif event.type is not EventType.MESSAGE_DELTA and event.depth == depth:
                blocks.add(event.data.get("block"))
        return len(blocks)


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
            await RunRecordRepository(session).finish(
                run_id,
                status="cancelled",
                last_seq=event.seq,
                usage={},
            )
            await ApprovalService(session).expire_run(run_id)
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

    async def resume_if_ready(self, run_id: UUID) -> bool:
        async with self._sessionmaker() as session:
            run = await RunRepository(session).get(run_id)
            if run is None or run.status not in SUSPENDED_STATUSES:
                return False
            if not await self._barrier.settled(session, run):
                return False
            if not await RunQueue(session).requeue(run_id):
                return False
            await session.commit()

        if await self.settle_if_cancelled(run_id):
            return False

        logger.info("run %s 等的都有结果了，续跑", run_id)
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
