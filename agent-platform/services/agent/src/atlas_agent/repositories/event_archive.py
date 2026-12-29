from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_base import LOCALES, localize
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_tenancy import TenantScope
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Run, RunEvent
from ..i18n import t
from .run import (
    _ARCHIVED_EXCLUDED,
)


class EventArchive:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def archived_events(self, run_id: UUID, *, after_seq: int) -> list[RunEvent]:
        stmt = (
            select(RunEvent)
            .where(RunEvent.run_uuid == run_id, RunEvent.seq > after_seq)
            .order_by(RunEvent.seq)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def archived_since_start(self, run_id: UUID) -> list[RunEvent]:
        started = (
            select(func.max(RunEvent.seq))
            .where(RunEvent.run_uuid == run_id, RunEvent.type == EventType.RUN_STARTED.value)
            .scalar_subquery()
        )
        stmt = (
            select(RunEvent)
            .where(RunEvent.run_uuid == run_id, RunEvent.seq >= started)
            .order_by(RunEvent.seq)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def archived_run_trace(self, run_id: UUID, *, limit: int = 5_000) -> list[RunEvent]:
        children = select(Run.run_uuid).where(
            (Run.parent_run_uuid == run_id) | (Run.root_run_uuid == run_id)
        )
        stmt = (
            select(RunEvent)
            .where((RunEvent.run_uuid == run_id) | RunEvent.run_uuid.in_(children))
            .order_by(RunEvent.thread_seq)
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def archived_thread_events(
        self, thread_id: UUID, *, after_seq: int, limit: int = 5_000
    ) -> list[RunEvent]:
        stmt = (
            select(RunEvent)
            .where(RunEvent.thread_uuid == thread_id, RunEvent.thread_seq > after_seq)
            .order_by(RunEvent.thread_seq)
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def thread_seq_window_floor(self, thread_id: UUID, *, keep: int) -> int:
        inner = (
            select(RunEvent.thread_seq)
            .where(RunEvent.thread_uuid == thread_id)
            .order_by(RunEvent.thread_seq.desc())
            .limit(keep)
            .subquery()
        )
        floor = (await self._session.execute(select(func.min(inner.c.thread_seq)))).scalar()
        return max(int(floor) - 1, 0) if floor else 0

    async def archived_thread_seqs(self, run_id: UUID, thread_seqs: list[int]) -> set[int]:
        if not thread_seqs:
            return set()
        stmt = select(RunEvent.thread_seq).where(
            RunEvent.run_uuid == run_id, RunEvent.thread_seq.in_(thread_seqs)
        )
        return set((await self._session.execute(stmt)).scalars())

    async def archive_events(self, events: list[TraceEvent], *, thread_id: UUID) -> None:
        rows: list[dict[str, Any]] = []
        for e in events:
            if e.type in _ARCHIVED_EXCLUDED or e.thread_seq <= 0:
                continue
            if e.type in _MERGED and rows and _same_block(rows[-1], e):
                prev = rows[-1]["data"]
                text = f"{prev.get('text') or ''}{e.data.get('text') or ''}"
                if e.type is EventType.THINKING_DELTA:
                    text = _capped(prev.get("text") or "", e.data.get("text") or "")
                rows[-1]["data"] = {**prev, "text": text}
                continue
            rows.append(
                {
                    "thread_uuid": thread_id,
                    "thread_seq": e.thread_seq,
                    "run_uuid": e.run_id,
                    "seq": e.seq,
                    "ts": e.ts,
                    "type": e.type.value,
                    "depth": e.depth,
                    "data": e.data,
                }
            )
        if not rows:
            return
        tenant = TenantScope.require()
        for row in rows:
            row["tenant_uuid"] = tenant
        await self._session.execute(insert(RunEvent), rows)

    async def thread_seq_floor(self, thread_id: UUID) -> int:
        stmt = select(func.max(RunEvent.thread_seq)).where(RunEvent.thread_uuid == thread_id)
        return int((await self._session.execute(stmt)).scalar() or 0)


_MERGED = frozenset({EventType.MESSAGE_DELTA, EventType.THINKING_DELTA})
_MAX_ARCHIVED_THINKING = 32_768
_THINKING_CUT = t("run.thinkingCut")
_THINKING_CUTS = tuple(_THINKING_CUT.to(locale) for locale in LOCALES)


def _capped(prev: str, more: str) -> str:
    if prev.endswith(_THINKING_CUTS):
        return prev
    text = prev + more
    if len(text) <= _MAX_ARCHIVED_THINKING:
        return text
    return text[:_MAX_ARCHIVED_THINKING] + localize(_THINKING_CUT)


def _same_block(row: dict[str, Any], event: TraceEvent) -> bool:
    return (
        row["type"] == event.type.value
        and row["run_uuid"] == event.run_id
        and row["data"].get("block") == event.data.get("block")
    )
