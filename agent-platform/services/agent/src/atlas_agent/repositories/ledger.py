from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from atlas_base import uuid7
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.calls import calls_in
from atlas_engine.contracts.ledger import REWRITE_COMPACT, Blocks, Entry, text_of
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Message
from ..db.session import fetch_one
from ..domain.references import ReferenceBlocks

__all__ = ["SPOKEN", "LedgerRepository", "entry_of"]

SPOKEN = (EntryKind.USER, EntryKind.REPLY)


def entry_of(row: Message) -> Entry:
    spoken = row.kind == EntryKind.USER
    return Entry(
        EntryKind(row.kind),
        ReferenceBlocks.spelled_out(row.content) if spoken else row.content,
        seq=row.seq,
        protocol=row.protocol or "",
        model=row.model or "",
        run_id=str(row.run_uuid) if row.run_uuid is not None else "",
    )


class LedgerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(
        self,
        thread_id: UUID,
        entries: Sequence[Entry],
        *,
        run_id: UUID | None,
        ids: Sequence[UUID] = (),
    ) -> list[Message]:
        if not entries:
            return []
        last = await self.last_seq(thread_id)
        named = [*ids, *(uuid7() for _ in entries[len(ids) :])]
        rows = [
            Message(
                message_uuid=message_id,
                thread_uuid=thread_id,
                run_uuid=run_id,
                seq=last + offset,
                kind=entry.kind.value,
                content=entry.content,
                protocol=entry.protocol or None,
                model=entry.model or None,
            )
            for offset, (message_id, entry) in enumerate(zip(named, entries, strict=True), 1)
        ]
        self._session.add_all(rows)
        await self._session.flush()
        return rows

    async def say(
        self, thread_id: UUID, content: Blocks, *, run_id: UUID, message_id: UUID | None = None
    ) -> Message:
        ids = [message_id] if message_id is not None else []
        rows = await self.append(
            thread_id, [Entry(EntryKind.USER, content)], run_id=run_id, ids=ids
        )
        return rows[0]

    async def get(self, message_id: UUID) -> Message | None:
        return await fetch_one(self._session, Message, Message.message_uuid == message_id)

    async def last_seq(self, thread_id: UUID) -> int:
        stmt = select(func.max(Message.seq)).where(Message.thread_uuid == thread_id)
        return int((await self._session.execute(stmt)).scalar() or 0)

    async def entries(
        self, thread_id: UUID, *, after: int = 0, run_id: UUID | None = None
    ) -> list[Entry]:
        return [entry_of(row) for row in await self.rows(thread_id, after=after, run_id=run_id)]

    async def rows(
        self, thread_id: UUID, *, after: int = 0, run_id: UUID | None = None
    ) -> list[Message]:
        wanted = Message.seq > after
        if run_id is not None:
            wanted = or_(wanted, Message.run_uuid == run_id)
        stmt = select(Message).where(Message.thread_uuid == thread_id, wanted).order_by(Message.seq)
        return list((await self._session.execute(stmt)).scalars())

    async def page(self, thread_id: UUID, *, before: int | None, limit: int) -> list[Message]:
        stmt = select(Message).where(Message.thread_uuid == thread_id, Message.kind.in_(SPOKEN))
        if before is not None:
            stmt = stmt.where(Message.seq < before)
        stmt = stmt.order_by(Message.seq.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars())

    async def last_compaction(self, thread_id: UUID) -> Entry | None:
        stmt = (
            select(Message)
            .where(Message.thread_uuid == thread_id, Message.kind == EntryKind.REWRITE)
            .order_by(Message.seq.desc())
        )
        # 逐个：改写里只有压缩那种带摘要，从最近的往前找，找到就停
        async for row in await self._session.stream_scalars(stmt):
            if any(block.get("type") == REWRITE_COMPACT for block in row.content):
                return entry_of(row)
        return None

    async def user_inputs(self, thread_id: UUID, *, limit: int = 100) -> list[Entry]:
        stmt = (
            select(Message)
            .where(Message.thread_uuid == thread_id, Message.kind == EntryKind.USER)
            .order_by(Message.seq.desc())
            .limit(limit)
        )
        rows = list((await self._session.execute(stmt)).scalars())
        return [entry_of(row) for row in reversed(rows)]

    async def answers(self, run_ids: Iterable[UUID]) -> dict[UUID, tuple[str, int]]:
        ids = set(run_ids)
        if not ids:
            return {}
        stmt = (
            select(Message.run_uuid, Message.content)
            .where(Message.run_uuid.in_(ids), Message.kind == EntryKind.REPLY)
            .order_by(Message.thread_uuid, Message.seq)
        )
        out: dict[UUID, tuple[str, int]] = {}
        for run_id, content in await self._session.execute(stmt):
            last_text, tool_calls = out.get(run_id, ("", 0))
            text = text_of(content).strip() or last_text
            out[run_id] = (text, tool_calls + len(calls_in(content)))
        return out

    async def last_words(self, run_ids: Iterable[UUID]) -> dict[UUID, str]:
        ids = set(run_ids)
        if not ids:
            return {}
        latest = (
            select(Message.run_uuid, func.max(Message.seq).label("seq"))
            .where(Message.run_uuid.in_(ids), Message.kind == EntryKind.REPLY)
            .group_by(Message.run_uuid)
            .subquery()
        )
        rows = await self._session.execute(
            select(Message.run_uuid, Message.content).join(
                latest, (Message.run_uuid == latest.c.run_uuid) & (Message.seq == latest.c.seq)
            )
        )
        return {
            run_id: "\n\n".join(
                str(block["text"])
                for block in content
                if block.get("type") == "text" and block.get("text")
            ).strip()
            for run_id, content in rows
            if run_id is not None
        }
