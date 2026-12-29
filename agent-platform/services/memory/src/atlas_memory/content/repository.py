from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Entry, MemoryInstance, Topic
from ..db.queries import json_contains
from ..errors import NotFound, TopicGone
from ..i18n import t
from .values import EntryFilter, TopicOut, topic_view

__all__ = ["ContentRepository", "pick"]


def pick(known: Mapping[int, Entry], numbers: Iterable[int]) -> list[Entry]:
    out: list[Entry] = []
    for number in numbers:
        if (entry := known.get(number)) is None:
            raise NotFound(
                t("entry.notFound", number=number), code="ENTRY_NOT_FOUND", number=number
            )
        out.append(entry)
    return out


class ContentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, *rows: Topic | Entry) -> None:
        self._session.add_all(rows)
        await self._session.flush()

    def add(self, entry: Entry) -> None:
        self._session.add(entry)

    async def flush(self) -> None:
        await self._session.flush()

    async def catalog(self, inst: MemoryInstance) -> list[Topic]:
        rows = await self._session.scalars(
            select(Topic)
            .where(Topic.instance_uuid == inst.uuid, Topic.status == "active")
            .order_by(Topic.id)
        )
        return list(rows)

    async def all_topics(self, inst: MemoryInstance) -> list[Topic]:
        rows = await self._session.scalars(
            select(Topic).where(Topic.instance_uuid == inst.uuid).order_by(Topic.id)
        )
        return list(rows)

    async def active_topic(self, inst: MemoryInstance, code: str) -> Topic | None:
        return await self._session.scalar(
            select(Topic).where(
                Topic.instance_uuid == inst.uuid, Topic.code == code, Topic.status == "active"
            )
        )

    async def active_topics(self, inst: MemoryInstance, codes: Iterable[str]) -> list[Topic]:
        wanted = set(codes)
        if not wanted:
            return []
        rows = await self._session.scalars(
            select(Topic)
            .where(
                Topic.instance_uuid == inst.uuid, Topic.code.in_(wanted), Topic.status == "active"
            )
            .order_by(Topic.id)
        )
        return list(rows)

    async def latest_topic(self, inst: MemoryInstance, code: str) -> Topic | None:
        return await self._session.scalar(
            select(Topic)
            .where(Topic.instance_uuid == inst.uuid, Topic.code == code)
            .order_by(Topic.id.desc())
            .limit(1)
        )

    async def require_topic(self, inst: MemoryInstance | None, code: str) -> Topic:
        if inst is None:
            raise _topic_not_found(code, [])
        found = await self.active_topic(inst, code)
        if found is not None:
            return found
        gone = await self.latest_topic(inst, code)
        catalog = [topic_view(t) for t in await self.catalog(inst)]
        if gone is None:
            raise _topic_not_found(code, catalog)
        raise TopicGone(
            t("topic.split", code=code)
            if gone.status == "split"
            else t("topic.deleted", code=code),
            topic=code,
            split_into=list(gone.split_into or []),
            catalog=catalog,
        )

    async def topics(self, inst: MemoryInstance, uuids: Iterable[UUID]) -> list[Topic]:
        ids = list(dict.fromkeys(uuids))
        if not ids:
            return []
        rows = await self._session.scalars(
            select(Topic).where(Topic.instance_uuid == inst.uuid, Topic.uuid.in_(ids))
        )
        return list(rows)

    async def sizes(self, topics: Iterable[Topic]) -> dict[UUID, tuple[int, int]]:
        await self._session.flush()
        rows = await self._session.execute(
            select(
                Entry.topic_uuid,
                func.count(),
                func.coalesce(func.sum(func.length(Entry.content)), 0),
            )
            .where(Entry.topic_uuid.in_([t.uuid for t in topics]), Entry.status == "active")
            .group_by(Entry.topic_uuid)
        )
        return {u: (int(n), int(c)) for u, n, c in rows.all()}

    async def entry(self, inst: MemoryInstance, number: int) -> Entry:
        [entry] = await self.entries(inst, [number])
        return entry

    async def entries(self, inst: MemoryInstance, numbers: Iterable[int]) -> list[Entry]:
        wanted = list(dict.fromkeys(numbers))
        if not wanted:
            return []
        rows = await self._session.scalars(
            select(Entry).where(Entry.instance_uuid == inst.uuid, Entry.number.in_(wanted))
        )
        return pick({e.number: e for e in rows}, wanted)

    async def active_entries(self, topics: Iterable[Topic]) -> dict[UUID, list[Entry]]:
        ids = [t.uuid for t in topics]
        if not ids:
            return {}
        out: dict[UUID, list[Entry]] = {}
        for entry in await self._session.scalars(
            select(Entry)
            .where(Entry.topic_uuid.in_(ids), Entry.status == "active")
            .order_by(Entry.number)
        ):
            out.setdefault(entry.topic_uuid, []).append(entry)
        return out

    async def linked(
        self, inst: MemoryInstance, numbers: Iterable[int], *, both_ways: bool = False
    ) -> dict[int, Entry]:
        mine = Entry.instance_uuid == inst.uuid
        link = (
            select(Entry.number, Entry.superseded_by)
            .where(mine, Entry.number.in_(list(numbers)))
            .cte("link", recursive=True)
        )
        step: Any = Entry.number == link.c.superseded_by
        if both_ways:
            step = sa.or_(step, Entry.superseded_by == link.c.number)
        link = link.union(select(Entry.number, Entry.superseded_by).join(link, step).where(mine))
        rows = await self._session.scalars(
            select(Entry).where(mine, Entry.number.in_(select(link.c.number)))
        )
        return {e.number: e for e in rows}

    async def search(
        self, inst: MemoryInstance, want: EntryFilter
    ) -> tuple[list[tuple[Entry, str]], int]:
        stmt = (
            select(Entry, Topic.code)
            .join(Topic, Topic.uuid == Entry.topic_uuid)
            .where(Entry.instance_uuid == inst.uuid)
        )
        if want.status != "all":
            stmt = stmt.where(Entry.status == want.status)
        if want.topic:
            stmt = stmt.where(Topic.code == want.topic)
        if want.source:
            stmt = stmt.where(Entry.source == want.source)
        if want.origin:
            stmt = stmt.where(json_contains(Entry.origin, want.origin))
        if want.q:
            stmt = stmt.where(Entry.content.ilike(f"%{want.q}%"))
        total = int(
            await self._session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        rows = await self._session.execute(
            stmt.order_by(Entry.number.desc()).offset(want.offset).limit(want.limit)
        )
        return [(e, c) for e, c in rows.all()], total

    async def delete_entries(self, inst: MemoryInstance, numbers: Iterable[int]) -> None:
        await self._session.execute(
            sa.delete(Entry).where(
                Entry.instance_uuid == inst.uuid, Entry.number.in_(list(numbers))
            )
        )

    async def purge(self, inst: MemoryInstance) -> None:
        await self._session.execute(sa.delete(Entry).where(Entry.instance_uuid == inst.uuid))
        await self._session.execute(sa.delete(Topic).where(Topic.instance_uuid == inst.uuid))


def _topic_not_found(code: str, catalog: list[TopicOut]) -> NotFound:
    return NotFound(
        t("topic.notFound", code=code), code="TOPIC_NOT_FOUND", topic=code, catalog=catalog
    )
