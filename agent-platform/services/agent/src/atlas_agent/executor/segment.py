from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from atlas_base import SOURCE_LOCALE, clipped, localize, speaking
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.messages import KIND_CHAT, StoredLike, StoredMessage, answered_calls
from atlas_engine.contracts.spec import AgentSpec, spec_for_subagent
from atlas_engine.runtime.messages import Transcript
from atlas_engine.runtime.translator import extract_text
from atlas_redis import RedisClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..approval import ApprovalService
from ..db.models import Agent, AgentVersion, Message, Run, Thread
from ..domain.references import ReferenceBlocks
from ..i18n import t
from ..outbound import CallIdentity, use_identity
from ..redisx import shared_events_redis, shared_redis
from ..repositories.carried_state import CarriedStateRepository
from ..repositories.cli_session import CliSessionRepository
from ..repositories.event_archive import EventArchive
from ..repositories.run import LeaseLost, RunRepository
from ..repositories.run_record import RunRecordRepository
from ..repositories.skill_usage import SkillUsageRepository
from ..repositories.thread import ThreadRepository
from ..repositories.thread_context import ThreadContextRepository
from ..schemas.agent import AgentSpecIn
from ..services.subagent import SubAgentResult
from ..settings import Settings
from ..stream.relay import EventRelay
from ..telemetry.run_trace import RunTrace
from .continuation import Continuation, Recovery
from .runtime import AgentRuntime, NativeRuntime, select_runtime
from .segment_data import Segment

logger = logging.getLogger(__name__)

_STATUS_BY_TERMINAL = {
    EventType.RUN_FINISHED: "succeeded",
    EventType.RUN_FAILED: "failed",
    EventType.RUN_CANCELLED: "cancelled",
}


def _last_chat_input(rows: list[Message]) -> int | None:
    for index in range(len(rows) - 1, -1, -1):
        if rows[index].role == "user" and rows[index].kind == KIND_CHAT:
            return index
    return None


def _spec_from_version(version: AgentVersion, agent: Agent | None) -> AgentSpec:
    given = AgentSpecIn.model_validate(version.spec)
    if agent is None:
        return given.to_engine(slug="agent", name="agent")
    return replace(
        given.to_engine(slug=agent.slug, name=agent.name),
        description=agent.description or "",
        auto_select=given.selects_automatically(agent.auth_subject),
    )


def _today() -> date:
    return datetime.now(UTC).date()


@dataclass(frozen=True)
class SegmentOutcome:
    kind: Literal["terminal", "suspended", "handed_off"]
    parent_to_resume: UUID | None = None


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


class SegmentLoader:
    async def spec(self, session: AsyncSession, thread: Thread, version: AgentVersion) -> AgentSpec:
        from ..repositories.agent import AgentRepository

        found = await AgentRepository(session).get(thread.agent_uuid)
        spec = _spec_from_version(version, found[0] if found is not None else None)

        if thread.subagent_name:
            return spec_for_subagent(spec, thread.subagent_name)
        if thread.model and spec.kind == "native":
            return replace(spec, model=replace(spec.model, model=thread.model))
        return spec

    async def load(
        self,
        session: AsyncSession,
        run: Run,
        thread: Thread,
        version: AgentVersion,
        spec: AgentSpec,
    ) -> Segment:
        approval_mode = (
            spec.approval.resolve(run.approval_mode or thread.approval_mode)
            if spec.kind == "native"
            else run.approval_mode
        )

        locale = run.locale or SOURCE_LOCALE
        cli: dict[str, Any] = {}
        cli_sessions = CliSessionRepository(session)
        if spec.kind == "cli" and (row := await cli_sessions.get(thread.thread_uuid)):
            cli = {
                "cli_session_id": row.agent_session_id,
                "cli_bridge_instance": row.bridge_instance,
                "cli_acked_seq": row.acked_seq,
            }

        context = await ThreadContextRepository(session).get(thread.thread_uuid)
        summary_upto = context.summary_upto if context is not None else None
        failures = context.failure_count if context is not None else 0
        compacted = context.compact_count if context is not None else 0
        loaded = context.loaded if context is not None else None

        rows = await RunRepository(session).history(thread.thread_uuid, after=summary_upto)
        if not rows:
            return Segment(
                **cli,
                locale=locale,
                timezone=run.timezone,
                compact_count=compacted,
                compaction_failures=failures,
                loaded=loaded,
                spec=spec,
                input_content="",
                thread=thread,
                agent_version_id=version.agent_version_uuid,
                approval_mode=approval_mode,
            )

        input_index = _last_chat_input(rows)

        resume = input_index is not None and input_index < len(rows) - 1

        stored = [
            StoredMessage(
                role=r.role,
                kind=r.kind,
                content=ReferenceBlocks.spelled_out(r.content),
                ref=str(r.message_uuid),
            )
            for r in rows
        ]
        if input_index is None or resume:
            history = stored
            input_content: Any = ""
            upto: datetime | None = rows[-1].created_at
        else:
            history = stored[:input_index]
            input_content = ReferenceBlocks.spelled_out(rows[input_index].content)
            upto = rows[input_index - 1].created_at if input_index > 0 else None

        waiting_on, decisions = await self.resume_state(session, run, history)

        return Segment(
            **cli,
            locale=locale,
            timezone=run.timezone,
            compact_count=compacted,
            compaction_failures=failures,
            loaded=loaded,
            spec=spec,
            input_content=input_content,
            question=rows[input_index].content if input_index is not None else "",
            history=history,
            summary=context.summary if context is not None and context.summary else None,
            history_upto=upto,
            thread=thread,
            agent_version_id=version.agent_version_uuid,
            resume=resume,
            input_at=rows[input_index].created_at if input_index is not None else None,
            start_seq=run.last_seq,
            prior_tokens=max(0, run.input_tokens - run.cache_read_tokens + run.output_tokens),
            base_depth=run.depth,
            waiting_on=waiting_on,
            decisions=decisions,
            approval_mode=approval_mode,
            run_state=await CarriedStateRepository(session).load(run.run_uuid),
        )

    async def resume_state(
        self, session: AsyncSession, run: Run, history: Sequence[StoredLike]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        waits = run.waiting_on if isinstance(run.waiting_on, dict) else {}
        answered = answered_calls(history)
        waits = {cid: w for cid, w in waits.items() if cid not in answered and isinstance(w, dict)}
        tokens: dict[Any, list[str]] = {}
        for wait in waits.values():
            tokens.setdefault(wait.get("reason"), []).append(str(wait.get("token") or ""))
        if unknown := tokens.keys() - {"approval", "subagent", "replay"}:
            logger.warning("run %s 的 waiting_on 里有未知 reason：%r", run.run_uuid, unknown)
        outcomes = await ApprovalService(session).results(tokens.get("approval", []))
        decisions: dict[str, Any] = {t: o for t, o in outcomes.items() if o["status"] != "pending"}
        decisions |= {t: {"status": "replay"} for t in tokens.get("replay", [])}
        decisions |= await SubAgentResult.of(session, tokens.get("subagent", []))
        return waits, decisions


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
        self.unarchived.append(self.end)
        self.last_seq = self.end.seq

    async def release_end(self) -> None:
        if self.end is not None:
            await self._relay.emit(self.end, thread_id=self.stream_thread_id)

    def archived(self) -> None:
        self.unarchived = []


class Checkpointer:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        instance: str,
        run_id: UUID,
        thread_id: UUID,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._instance = instance
        self._run_id = run_id
        self._thread_id = thread_id
        self._mode: str | None = None
        self._state: dict[str, Any] = {}
        self._loaded: dict[str, Any] | None = None

    def observe(self, event: TraceEvent) -> None:
        if event.type is EventType.AGENT_MODE and event.data.get("source") == "plan_approved":
            self._mode = str(event.data.get("effective") or "") or None
        elif event.type is EventType.TODOS_UPDATED:
            self._state["todos"] = event.data.get("todos") or []
        elif event.type is EventType.STAGE_COMPLETED and event.data.get("loaded") is not None:
            self._loaded = dict(event.data["loaded"])

    async def checkpoint(self, rows: list[StoredMessage], events: EventPipeline) -> None:
        async with self._sessionmaker() as session:
            await RunRecordRepository(session).checkpoint(
                self._run_id, owner=self._instance, last_seq=events.last_seq
            )
            if rows:
                await ThreadRepository(session).add_messages(
                    thread_id=self._thread_id, messages=rows, run_id=self._run_id
                )
            await self.save_changes(session)
            await EventArchive(session).archive_events(
                events.unarchived, thread_id=events.stream_thread_id
            )
            await session.commit()
        events.archived()
        self._mode, self._state, self._loaded = None, {}, None

    async def save_changes(self, session: AsyncSession) -> None:
        if self._mode:
            await session.execute(
                update(Run).where(Run.run_uuid == self._run_id).values(approval_mode=self._mode)
            )
            await session.execute(
                update(Thread)
                .where(Thread.thread_uuid == self._thread_id)
                .values(approval_mode=self._mode)
            )
        await CarriedStateRepository(session).save(self._run_id, self._state)
        if self._loaded is not None:
            await ThreadContextRepository(session).save_loaded(self._thread_id, self._loaded)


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
        redis = self._redis()
        relay = EventRelay(shared_events_redis(), ttl_s=self._settings.run_events_ttl_s)
        thread_id: UUID | None = None
        parent_run_id: UUID | None = None
        suspended = False
        interrupted = False

        try:
            async with self._sessionmaker() as session:
                records = RunRecordRepository(session)
                loaded = await records.load_for_execution(run_id)
                if loaded is None:
                    logger.error("run %s 的会话或配置版本不存在，判失败", run_id)
                    await records.finish(
                        run_id,
                        status="failed",
                        last_seq=0,
                        usage={},
                        error_kind="orphaned",
                        error_message=t("run.chatGone"),
                        owner=self._instance,
                    )
                    await ApprovalService(session).expire_run(run_id)
                    await session.commit()
                    return SegmentOutcome("terminal")
                run, thread, version = loaded
                thread_id = thread.thread_uuid
                slot.thread_id = thread_id
                initiator = run.created_by_uuid or thread.created_by_uuid
                use_identity(
                    CallIdentity(
                        uid=initiator,
                        auth_uid=run.auth_uid or initiator,
                        tenant_id=str(run.tenant_uuid),
                    )
                )
                parent_run_id = run.parent_run_uuid
                stream_thread_id = thread.stream_thread_id
                seq_floor = await EventArchive(session).thread_seq_floor(stream_thread_id)

                spec = await self._loader.spec(session, thread, version)
                recovery: Recovery | None = None
                if takeover is not None:
                    recovery = await self._continuation.takeover.recover(
                        session, run, thread, relay, takeover, still_running=spec.kind == "cli"
                    )
                    await session.refresh(run)
                segment = await self._loader.load(session, run, thread, version, spec)
                resumed = recovery.event if recovery is not None else None
                if recovery is not None:
                    segment = replace(recovery.apply(segment), takeover=takeover)
                await records.mark_running(run_id)
                await session.commit()

            slot.cli = segment.spec.kind == "cli"
            events = EventPipeline(
                relay,
                stream_thread_id=stream_thread_id,
                seq_floor=seq_floor,
                last_seq=segment.start_seq,
            )
            checkpointer = Checkpointer(
                self._sessionmaker, instance=self._instance, run_id=run_id, thread_id=thread_id
            )
            with contextlib.suppress(Exception):
                lease_s = self._settings.run_lease_s
                await relay.renew_thread_locks({thread_id: run_id}, ttl_s=lease_s)
            if resumed is not None:
                await events.accept(resumed)
            if slot.drain and slot.cli:
                raise asyncio.CancelledError

            assistant_content: list[dict] | None = None
            usage: dict[str, int] = {}
            title: dict[str, Any] | None = None
            transcript = Transcript()
            hand_off = False
            runtime = self._runtimes.select(segment)
            stream = runtime.run_turn(
                segment, run_id=run_id, redis=redis, relay=relay, transcript=transcript
            )
            with RunTrace.start(
                segment,
                run_id=str(run_id),
                parent_run_id=str(parent_run_id) if parent_run_id else None,
            ) as run_trace:
                async with contextlib.aclosing(stream):
                    async for event in stream:
                        run_trace.observe(event)

                        if event.ends_segment:
                            await events.hold_end(event)
                            break

                        await events.accept(event)
                        checkpointer.observe(event)
                        if event.type is EventType.MESSAGE_COMPLETED:
                            assistant_content = event.data.get("content")
                        elif event.type is EventType.USAGE_UPDATED:
                            usage = {k: v for k, v in event.data.items() if isinstance(v, int)}
                        elif event.type is EventType.TITLE_GENERATED:
                            title = dict(event.data)

                        if rows := transcript.checkpoint_rows():
                            await checkpointer.checkpoint(rows, events)
                        if (
                            slot.drain
                            and transcript.flushed == len(transcript.messages)
                            and not transcript.pending_calls()
                        ):
                            hand_off = True
                            break

            if hand_off:
                interrupted = True
                if events.unarchived:
                    with contextlib.suppress(Exception):
                        await checkpointer.checkpoint([], events)
                return SegmentOutcome("handed_off")

            suspended = events.end is not None and events.end.type is EventType.RUN_SUSPENDED

            slot.settled = True
            await self._persist(
                run_id=run_id,
                thread_id=thread_id,
                events=events,
                checkpointer=checkpointer,
                assistant_content=assistant_content,
                usage=usage,
                title=title,
                transcript=transcript,
                suspended=suspended,
            )
            await events.release_end()

            if suspended:
                return SegmentOutcome("suspended")

            return SegmentOutcome("terminal", parent_to_resume=parent_run_id)
        except asyncio.CancelledError:
            interrupted = True
            raise
        except LeaseLost:
            slot.lost = True
            raise
        finally:
            if not suspended and not interrupted and not slot.lost:
                with contextlib.suppress(Exception):
                    await relay.clear_cancel(run_id)
                    if thread_id is not None:
                        await relay.release_thread_lock(thread_id, owner=run_id)

    async def _persist(
        self,
        *,
        run_id: UUID,
        thread_id: UUID,
        events: EventPipeline,
        checkpointer: Checkpointer,
        assistant_content: list[dict] | None,
        usage: dict[str, int],
        title: dict[str, Any] | None,
        transcript: Transcript,
        suspended: bool,
    ) -> None:
        segment_end = events.end
        terminal = None if suspended else segment_end
        status = _STATUS_BY_TERMINAL.get(terminal.type, "failed") if terminal else "failed"
        error_kind = None
        error_message = None
        if terminal is not None and terminal.type is EventType.RUN_FAILED:
            error_kind = terminal.data.get("error_kind")
            message = terminal.data.get("message", "")
            error_message = clipped(message if isinstance(message, str) else str(message), 2000)
        elif terminal is None and not suspended:
            error_kind = "interrupted"
            error_message = t("run.noEnd")
        waits = (segment_end.data.get("waiting_on") or []) if suspended and segment_end else []
        waiting_on = {
            str(wait["tool_call_id"]): {
                "reason": str(wait.get("reason", "")),
                "token": str(wait.get("token", "")),
            }
            for wait in waits
            if isinstance(wait, dict) and wait.get("tool_call_id")
        }

        async with self._sessionmaker() as session:
            records = RunRecordRepository(session)
            threads = ThreadRepository(session)
            if transcript:
                await threads.add_messages(
                    thread_id=thread_id,
                    messages=transcript.remaining_rows(waiting=waiting_on),
                    run_id=run_id,
                )
            elif assistant_content and extract_text(assistant_content):
                await threads.add_message(
                    thread_id=thread_id,
                    role="assistant",
                    content=assistant_content,
                    run_id=run_id,
                )
            await checkpointer.save_changes(session)
            if title is not None:
                await threads.set_generated_title(
                    thread_id,
                    title=localize(title.get("title", "")),
                    degraded=bool(title.get("degraded")),
                )
            if suspended:
                await records.suspend(
                    run_id,
                    last_seq=events.last_seq,
                    usage=usage,
                    waiting_on=waiting_on,
                    owner=self._instance,
                )
            else:
                await records.finish(
                    run_id,
                    status=status,
                    last_seq=events.last_seq,
                    usage=usage,
                    error_kind=error_kind,
                    error_message=error_message,
                    owner=self._instance,
                )
            await EventArchive(session).archive_events(
                events.unarchived, thread_id=events.stream_thread_id
            )
            if not suspended:
                await ApprovalService(session).expire_run(run_id)
                await SkillUsageRepository(session).record_run(
                    run_id, succeeded=status == "succeeded", day=_today()
                )
            await records.touch_thread(thread_id)
            await session.commit()

    async def force_fail(self, run_id: UUID) -> None:
        async with self._sessionmaker() as session:
            await RunRecordRepository(session).finish(
                run_id,
                status="failed",
                last_seq=0,
                usage={},
                error_kind="internal_error",
                error_message=t("run.internalError"),
                owner=self._instance,
            )
            await ApprovalService(session).expire_run(run_id)
            await session.commit()
