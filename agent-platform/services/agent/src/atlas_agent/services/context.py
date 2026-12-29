from __future__ import annotations

from typing import Annotated, Any, TypedDict, cast
from uuid import UUID

from atlas_engine.contracts.events import ContextUsage
from atlas_engine.contracts.spec import resolve_summarizer_model
from pydantic import SkipValidation
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Agent, AgentVersion, RunEvent, Thread
from ..db.session import fetch_one
from ..errors import Conflict, NotFound, ThreadLocked
from ..i18n import t
from ..repositories.run import RunRepository
from ..repositories.thread_context import ThreadContextRepository
from ..services.model_access import ModelResolver
from ..settings import Settings
from ..stream.relay import EventRelay
from .compaction import thread_summarizer
from .thread_serial import ThreadSerial

__all__ = ["CompactedOut", "ContextPanel", "ThreadContextOut"]


class ContextSummaryOut(TypedDict):
    present: bool
    chars: int
    upto: str | None
    compact_count: int


class ThreadContextOut(TypedDict):
    usage: Annotated[ContextUsage, SkipValidation] | None
    usage_at: str | None
    summary: ContextSummaryOut
    compaction_failures: int
    compaction_disabled: bool


class CompactedOut(TypedDict):
    summary: str
    messages_summarized: int
    model: str


class ContextPanel:
    def __init__(
        self, session: AsyncSession, settings: Settings, relay: EventRelay, model_builder: Any
    ) -> None:
        self._s = session
        self._settings = settings
        self._build_model = model_builder
        self._serial = ThreadSerial(RunRepository(session), relay, lease_s=settings.run_lease_s)

    async def _thread(self, thread_id: UUID) -> Thread:
        thread = await fetch_one(self._s, Thread, Thread.thread_uuid == thread_id)
        if thread is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        return thread

    async def status(self, thread_id: UUID) -> ThreadContextOut:
        thread = await self._thread(thread_id)
        row = await self._s.scalar(
            select(RunEvent)
            .where(
                RunEvent.thread_uuid == thread.stream_thread_id,
                RunEvent.type == "context.usage",
                RunEvent.depth == 0,
            )
            .order_by(RunEvent.thread_seq.desc())
            .limit(1)
        )
        context = await ThreadContextRepository(self._s).get(thread_id)
        failures = context.failure_count if context is not None else 0
        summary = context.summary if context is not None else None
        upto = context.summary_upto if context is not None else None
        return {
            "usage": cast(ContextUsage, row.data) if row is not None else None,
            "usage_at": row.ts.isoformat() if row is not None else None,
            "summary": {
                "present": bool(summary),
                "chars": len(summary or ""),
                "upto": upto.isoformat() if upto else None,
                "compact_count": context.compact_count if context is not None else 0,
            },
            "compaction_failures": failures,
            "compaction_disabled": failures >= 3,
        }

    async def compact(self, thread_id: UUID, *, focus: str = "") -> CompactedOut:
        thread = await self._thread(thread_id)
        try:
            async with self._serial.hold(thread_id):
                return await self._compact(thread, focus=focus)
        except ThreadLocked as exc:
            raise Conflict(t("chat.condenseLater"), thread_id=str(thread_id)) from exc

    async def _compact(self, thread: Thread, *, focus: str) -> CompactedOut:
        thread_id = thread.thread_uuid
        runs = RunRepository(self._s)
        context = await ThreadContextRepository(self._s).get(thread_id)
        rows = await runs.history(
            thread_id, after=context.summary_upto if context is not None else None
        )
        if len(rows) < 2:
            raise Conflict(t("chat.nothingToCondense"), thread_id=str(thread_id))

        agent = await fetch_one(self._s, Agent, Agent.agent_uuid == thread.agent_uuid)
        if agent is None:
            raise NotFound(
                t("chat.agentGone", agent_uuid=thread.agent_uuid), thread_id=str(thread_id)
            )
        version = await self._s.scalar(
            select(AgentVersion)
            .where(AgentVersion.agent_uuid == agent.agent_uuid)
            .order_by(AgentVersion.version.desc())
            .limit(1)
        )
        spec = (version.spec if version is not None else {}) or {}
        comp = spec.get("compaction") or {}
        model = resolve_summarizer_model(
            comp.get("summarizer_model"), (spec.get("model") or {}).get("model") or ""
        )
        _, endpoint = await ModelResolver(self._settings).resolve(
            agent.agent_uuid, agent.name, [model]
        )
        summarizer = thread_summarizer(self._build_model, model, endpoint=endpoint)
        summary = await summarizer.summarize_history(
            rows, summary=context.summary if context is not None else None, focus=focus
        )

        await ThreadContextRepository(self._s).save_summary(
            thread_id, summary=summary, upto=rows[-1].created_at
        )
        await self._s.commit()
        return {"summary": summary, "messages_summarized": len(rows), "model": summarizer.model}
