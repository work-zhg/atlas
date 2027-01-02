from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal, Protocol
from uuid import UUID

from atlas_base import SOURCE_LOCALE, speaking, utcnow
from atlas_engine.contracts import EngineError
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.runtime import extract_text
from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Run, Thread
from ..i18n import t
from ..outbound import CallIdentity, use_identity
from ..redisx import shared_events_redis, shared_redis
from ..repositories.event_archive import EventArchive
from ..repositories.run import LeaseLost, RunRepository
from ..repositories.run_record import RunRecordRepository
from ..settings import Settings
from ..stream.relay import EventRelay
from ..telemetry.run_trace import RunTrace
from .closing import Ended, RunLeftovers, SegmentClosing
from .continuation import Continuation
from .journal import EventPipeline, SegmentJournal
from .loading import SegmentLoader
from .runtime import AgentRuntime, NativeRuntime, select_runtime
from .segment_data import Segment
from .titling import Untitled

if TYPE_CHECKING:
    from .continuation import Recovery

__all__ = ["RuntimeRegistry", "SegmentControl", "SegmentExecution", "SegmentOutcome"]

logger = logging.getLogger(__name__)

STALLED_TAKEOVERS = 3


@dataclass(frozen=True)
class SegmentOutcome:
    kind: Literal["terminal", "suspended", "handed_off"]
    parent_to_resume: UUID | None = None
    untitled: Untitled | None = None


class SegmentControl(Protocol):
    thread_id: UUID | None
    settled: bool
    lost: bool
    drain: bool
    cli: bool


class RuntimeRegistry:
    def __init__(self, *, native: NativeRuntime, cli: AgentRuntime | None = None) -> None:
        self._native = native
        self._cli = cli

    def select(self, segment: Segment) -> AgentRuntime:
        return select_runtime(segment, native=self._native, cli=self._cli)


@dataclass(frozen=True)
class _Opened:
    segment: Segment
    parent_run_id: UUID | None
    stream_thread_id: UUID
    seq_floor: int
    stalled: bool = False
    resumed: TraceEvent | None = None


class SegmentExecution:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        instance: str,
        runtimes: RuntimeRegistry,
        continuation: Continuation,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._instance = instance
        self._runtimes = runtimes
        self._continuation = continuation
        self._loader = SegmentLoader()

    def _redis(self) -> RedisClient:
        return shared_redis()

    async def run(
        self, run_id: UUID, slot: SegmentControl, takeover: str | None = None
    ) -> SegmentOutcome:
        async with self._sessionmaker() as session:
            locale = await RunRecordRepository(session).locale(run_id)
        with speaking(locale or SOURCE_LOCALE):
            return await self._run(run_id, slot, takeover)

    async def _run(
        self, run_id: UUID, slot: SegmentControl, takeover: str | None
    ) -> SegmentOutcome:
        relay = EventRelay(shared_events_redis(), ttl_s=self._settings.run_events_ttl_s)
        outcome: SegmentOutcome | None = None
        interrupted = False
        try:
            opened = await self._open(run_id, slot, relay, takeover)
            outcome = (
                await self._work(run_id, slot, relay, opened)
                if opened is not None
                else SegmentOutcome("terminal")
            )
            return outcome
        except asyncio.CancelledError:
            interrupted = True
            raise
        except LeaseLost:
            slot.lost = True
            raise
        finally:
            goes_on = outcome is not None and outcome.kind != "terminal"
            if not goes_on and not interrupted and not slot.lost:
                with contextlib.suppress(Exception):
                    await relay.clear_cancel(run_id)
                    if slot.thread_id is not None:
                        await relay.release_thread_lock(slot.thread_id, owner=run_id)

    async def _open(
        self, run_id: UUID, slot: SegmentControl, relay: EventRelay, takeover: str | None
    ) -> _Opened | None:
        async with self._sessionmaker() as session:
            records = RunRecordRepository(session)
            found = await records.load_for_execution(run_id)
            if found is None:
                logger.error("run %s 的会话或配置版本不存在，判失败", run_id)
                await self._orphaned(session, run_id)
                return None
            run, thread, version = found
            slot.thread_id = thread.thread_uuid
            _speak_for(run, thread)
            stream_thread_id = thread.stream_thread_id
            seq_floor = await EventArchive(session).thread_seq_floor(stream_thread_id)
            spec = await self._loader.spec(session, run, thread, version)
            slot.cli = spec.kind == "cli"
            recovery: Recovery | None = None
            if takeover is not None:
                recovery = await self._continuation.takeover.recover(
                    session, run, thread, relay, takeover, still_running=slot.cli
                )
                await session.refresh(run)
            segment = await self._loader.load(session, run, thread, version, spec)
            if recovery is not None:
                segment = replace(recovery.apply(segment), takeover=takeover)
            await records.mark_running(run_id)
            opened = _Opened(
                segment,
                parent_run_id=run.parent_run_uuid,
                stream_thread_id=stream_thread_id,
                seq_floor=seq_floor,
                stalled=run.stalled_takeovers >= STALLED_TAKEOVERS,
                resumed=recovery.event if recovery is not None else None,
            )
            await session.commit()
        with contextlib.suppress(Exception):
            await relay.renew_thread_locks(
                {segment.thread_id: run_id}, ttl_s=self._settings.run_lease_s
            )
        return opened

    async def _orphaned(self, session: AsyncSession, run_id: UUID) -> None:
        await RunRecordRepository(session).finish(
            run_id,
            status="failed",
            last_seq=0,
            usage={},
            error_kind="orphaned",
            error_message=t("run.chatGone"),
            owner=self._instance,
        )
        run = await RunRepository(session).get(run_id)
        if run is not None:
            await RunLeftovers.clear(session, run_id, run.thread_uuid, broke=True)
        await session.commit()

    async def _reload(self, run_id: UUID) -> Segment:
        async with self._sessionmaker() as session:
            found = await RunRecordRepository(session).load_for_execution(run_id)
            if found is None:
                raise RuntimeError(f"run {run_id} 接着跑的时候找不到它的会话了")
            run, thread, version = found
            spec = await self._loader.spec(session, run, thread, version)
            return await self._loader.load(session, run, thread, version, spec)

    async def _work(
        self, run_id: UUID, slot: SegmentControl, relay: EventRelay, opened: _Opened
    ) -> SegmentOutcome:
        segment = opened.segment
        events = EventPipeline(
            relay,
            stream_thread_id=opened.stream_thread_id,
            seq_floor=opened.seq_floor,
            last_seq=segment.start_seq,
        )
        closing = SegmentClosing(
            self._sessionmaker, instance=self._instance, run_id=run_id, thread_id=segment.thread_id
        )
        if opened.resumed is not None:
            await events.accept(opened.resumed)
        if slot.drain and slot.cli:
            raise asyncio.CancelledError
        if opened.stalled:
            await events.hold_end(_failed(run_id, segment, events, "run_stuck", t("run.stalled")))
            slot.settled = True
            await closing.close(events, Ended())
            await events.release_end()
            return SegmentOutcome("terminal", parent_to_resume=opened.parent_run_id)
        # 逐段：答完的那一刻又收到插话，就在原来的位置上接着跑一段
        while True:
            ended = await self._pass(run_id, slot, relay, events, segment, opened.parent_run_id)
            if events.end is None:
                await closing.hand_over(events, ended)
                return SegmentOutcome("handed_off")
            end = events.end
            slot.settled = True
            done = await closing.close(events, ended)
            await events.release_end()
            if done:
                break
            slot.settled = False
            segment = await self._reload(run_id)
        if end.type is EventType.RUN_SUSPENDED:
            return SegmentOutcome("suspended")
        return SegmentOutcome(
            "terminal",
            parent_to_resume=opened.parent_run_id,
            untitled=_untitled(run_id, segment, ended) if _answered(end) else None,
        )

    async def _pass(
        self,
        run_id: UUID,
        slot: SegmentControl,
        relay: EventRelay,
        events: EventPipeline,
        segment: Segment,
        parent_run_id: UUID | None,
    ) -> Ended:
        ended = Ended()
        try:
            ended = await self._stream(run_id, slot, relay, events, segment, parent_run_id, ended)
        except LeaseLost:
            raise
        except EngineError as exc:
            logger.warning("run %s 失败（%s）：%s", run_id, exc.kind, exc.message)
            failed = _failed(run_id, segment, events, exc.kind, exc.message, **exc.details)
            await events.hold_end(failed)
        except Exception:
            logger.exception("run %s 执行时出了没料到的错", run_id)
            message = t("run.internalError")
            await events.hold_end(_failed(run_id, segment, events, "internal_error", message))
        if events.end is None and not (slot.drain and not slot.cli):
            message = t("run.noEnd")
            await events.hold_end(_failed(run_id, segment, events, "interrupted", message))
        return ended

    async def _stream(
        self,
        run_id: UUID,
        slot: SegmentControl,
        relay: EventRelay,
        events: EventPipeline,
        segment: Segment,
        parent_run_id: UUID | None,
        ended: Ended,
    ) -> Ended:
        journal = SegmentJournal(
            self._sessionmaker,
            events,
            instance=self._instance,
            run_id=run_id,
            thread_id=segment.thread_id,
            seq=segment.last_entry,
        )
        stream = self._runtimes.select(segment).run_turn(
            segment,
            run_id=run_id,
            redis=self._redis(),
            relay=relay,
            journal=journal,
            yielding=lambda: slot.drain,
        )
        tracing = RunTrace.start(
            segment,
            run_id=str(run_id),
            parent_run_id=str(parent_run_id) if parent_run_id else None,
        )
        with tracing as trace:
            async with contextlib.aclosing(stream):
                async for event in stream:
                    trace.observe(event)
                    if event.ends_segment:
                        await events.hold_end(event)
                        break
                    await events.accept(event)
                    journal.observe(event)
                    if event.type is EventType.MESSAGE_COMPLETED:
                        ended.answer = list(event.data.get("content") or [])
                    elif event.type is EventType.USAGE_UPDATED:
                        ended.usage = {k: v for k, v in event.data.items() if isinstance(v, int)}
        ended.keep_answer = slot.cli
        return ended

    async def force_fail(self, run_id: UUID) -> None:
        async with self._sessionmaker() as session:
            run = await RunRepository(session).get(run_id)
            if run is None:
                return
            await RunRecordRepository(session).finish(
                run_id,
                status="failed",
                last_seq=run.last_seq,
                usage={},
                error_kind="internal_error",
                error_message=t("run.internalError"),
                owner=self._instance,
            )
            await RunLeftovers.clear(session, run_id, run.thread_uuid, broke=True)
            await session.commit()


def _speak_for(run: Run, thread: Thread) -> None:
    initiator = run.created_by_uuid or thread.created_by_uuid
    use_identity(
        CallIdentity(
            uid=initiator, auth_uid=run.auth_uid or initiator, tenant_id=str(run.tenant_uuid)
        )
    )


def _failed(
    run_id: UUID,
    segment: Segment,
    events: EventPipeline,
    kind: str,
    message: str,
    **details: Any,
) -> TraceEvent:
    factory = EventFactory(run_id, utcnow, start_seq=events.last_seq, base_depth=segment.base_depth)
    return factory.make(
        EventType.RUN_FAILED,
        {"error_kind": kind, "message": message, "retryable": False, **details},
    )


def _answered(end: TraceEvent) -> bool:
    return end.type is EventType.RUN_FINISHED


def _untitled(run_id: UUID, segment: Segment, ended: Ended) -> Untitled | None:
    if segment.thread.title_source != "pending" or segment.base_depth:
        return None
    return Untitled(
        run_id=run_id,
        thread_id=segment.thread_id,
        stream_thread_id=segment.thread.stream_thread_id,
        question=extract_text(segment.question),
        answer=extract_text(ended.answer),
    )
