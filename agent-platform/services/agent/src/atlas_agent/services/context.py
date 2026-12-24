"""会话的上下文状态与手动压缩（doc/context-management-design.html §16）。

    status   最近一次模型调用的上下文构成与用量（来自归档的 context.usage 事件）+ 摘要 / 熔断状态
    compact  手动压缩：把摘要之后的全部历史并入新摘要（可附「重点保留什么」），下一轮生效

★ 手动压缩只在会话空闲时做（有在跑的 run 时 409），压缩期间占住会话：与 run 并发改摘要会互相覆盖。
"""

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
    #: 摘要覆盖到哪条消息（它的时间）
    upto: str | None
    compact_count: int


class ThreadContextOut(TypedDict):
    #: 最近一次模型调用的上下文构成与用量：context.usage 事件的内容，还没调过模型是空
    usage: Annotated[ContextUsage, SkipValidation] | None
    usage_at: str | None
    summary: ContextSummaryOut
    compaction_failures: int
    #: 自动压缩连着失败几次就停用
    compaction_disabled: bool


class CompactedOut(TypedDict):
    summary: str
    #: 有几条消息并进了摘要
    messages_summarized: int
    #: 写摘要用的模型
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
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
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
        """压缩期间占住会话：这时提交的一轮得到 409，不会和它互相覆盖摘要。"""
        thread = await self._thread(thread_id)
        try:
            async with self._serial.hold(thread_id):
                return await self._compact(thread, focus=focus)
        except ThreadLocked as exc:
            raise Conflict(
                "会话里有正在执行的一轮，结束后再压缩", thread_id=str(thread_id)
            ) from exc

    async def _compact(self, thread: Thread, *, focus: str) -> CompactedOut:
        thread_id = thread.thread_uuid
        runs = RunRepository(self._s)
        context = await ThreadContextRepository(self._s).get(thread_id)
        rows = await runs.history(
            thread_id, after=context.summary_upto if context is not None else None
        )
        if len(rows) < 2:
            raise Conflict("没有可压缩的新内容", thread_id=str(thread_id))

        agent = await fetch_one(self._s, Agent, Agent.agent_uuid == thread.agent_uuid)
        if agent is None:
            raise NotFound(
                f"会话的智能体 {thread.agent_uuid} 不存在，不能压缩", thread_id=str(thread_id)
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
        # 智能体的客户端 Key，摘要模型要在它的可用模型里（同 Run 开始的检查）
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
