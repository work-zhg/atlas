from __future__ import annotations

from dataclasses import replace
from typing import Annotated, TypedDict, cast
from uuid import UUID

from atlas_engine.contracts.events import ContextUsage
from atlas_engine.contracts.ledger import REWRITE_COMPACT, Entry
from atlas_engine.contracts.model import ModelTraits
from atlas_engine.contracts.spec import AgentSpec, resolve_summarizer_model
from atlas_engine.runtime import ContextPorts, compact_ledger
from pydantic import SkipValidation
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import RunEvent, Thread, ThreadContext
from ..db.session import fetch_one
from ..errors import Conflict, NotFound, ThreadLocked
from ..i18n import t
from ..providers.llm.model_builder import ModelBuilder
from ..repositories.agent import AgentRepository
from ..repositories.ledger import LedgerRepository
from ..repositories.run import RunRepository
from ..repositories.thread_context import ThreadContextRepository
from ..settings import Settings
from ..stream.relay import EventRelay
from .agent_spec import spec_of
from .condensing import history_dirs, summarizer
from .model_access import ModelResolver, ResolvedModel
from .model_window import ModelWindow
from .thread_serial import ThreadSerial

__all__ = ["CompactedOut", "ContextPanel", "ThreadContextOut"]


class ContextSummaryOut(TypedDict):
    present: bool
    chars: int
    compact_count: int


class ThreadContextOut(TypedDict):
    usage: Annotated[ContextUsage, SkipValidation] | None
    usage_at: str | None
    summary: ContextSummaryOut


class CompactedOut(TypedDict):
    summary: str
    messages_summarized: int
    model: str


class ContextPanel:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        relay: EventRelay,
        model_builder: ModelBuilder | None = None,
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
        rewrite = await LedgerRepository(self._s).last_compaction(thread_id) if context else None
        summary = _summary_of(rewrite) if rewrite is not None else ""
        return {
            "usage": cast(ContextUsage, row.data) if row is not None else None,
            "usage_at": row.ts.isoformat() if row is not None else None,
            "summary": {
                "present": bool(summary),
                "chars": len(summary),
                "compact_count": context.compact_count if context is not None else 0,
            },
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
        spec = await self._spec(thread)
        entries = await self._entries(thread_id)
        writer, ports, traits = await self._writer(thread, spec)
        await self._s.commit()
        made = await compact_ledger(spec, ports, traits, entries, focus=focus)
        if made is None:
            raise Conflict(t("chat.nothingToCondense"), thread_id=str(thread_id))
        await LedgerRepository(self._s).append(thread_id, [made.entry], run_id=None)
        contexts = ThreadContextRepository(self._s)
        await contexts.compacted(thread_id, _compacted_to(made.entry))
        await contexts.forget_opening(thread_id)
        await self._s.commit()
        return {
            "summary": _summary_of(made.entry),
            "messages_summarized": int(made.event["messages_summarized"]),
            "model": writer.model,
        }

    async def _spec(self, thread: Thread) -> AgentSpec:
        found = await AgentRepository(self._s).get(thread.agent_uuid)
        if found is None:
            raise NotFound(
                t("chat.agentGone", agent_uuid=thread.agent_uuid),
                thread_id=str(thread.thread_uuid),
            )
        agent, version = found
        spec = spec_of(version, agent)
        if spec.kind != "native" or self._build_model is None:
            raise Conflict(t("chat.nothingToCondense"), thread_id=str(thread.thread_uuid))
        if thread.model:
            return replace(spec, model=replace(spec.model, model=thread.model))
        return spec

    async def _entries(self, thread_id: UUID) -> list[Entry]:
        context: ThreadContext | None = await ThreadContextRepository(self._s).get(thread_id)
        after = context.compacted_to if context is not None else 0
        return await LedgerRepository(self._s).entries(thread_id, after=after)

    async def _writer(
        self, thread: Thread, spec: AgentSpec
    ) -> tuple[ResolvedModel, ContextPorts, ModelTraits]:
        assert self._build_model is not None
        name = resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model)
        key, endpoint = await ModelResolver(self._settings).resolve(
            thread.agent_uuid, spec.name, [spec.model.model, name]
        )
        main, entry = key.get(spec.model.model), key.get(name)
        assert main is not None and entry is not None
        window = await ModelWindow.of(
            self._s, main, fallback=self._settings.context_window_fallback
        )
        writer = ResolvedModel(entry, endpoint.for_session(thread.thread_uuid))
        ports = ContextPorts(
            summarize=summarizer(self._build_model, writer),
            window_assumed=window.assumed,
            **history_dirs(thread),
        )
        return writer, ports, main.traits(window=window.tokens)


def _compaction(entry: Entry) -> dict[str, object]:
    return next(block for block in entry.content if block.get("type") == REWRITE_COMPACT)


def _summary_of(entry: Entry) -> str:
    return str(_compaction(entry).get("summary") or "")


def _compacted_to(entry: Entry) -> int:
    return int(str(_compaction(entry)["to"]))
