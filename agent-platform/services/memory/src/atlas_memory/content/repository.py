"""读写 mem_topic、mem_entry。"""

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
from .values import EntryFilter, TopicOut, topic_view

__all__ = ["ContentRepository", "pick"]


def pick(known: Mapping[int, Entry], numbers: Iterable[int]) -> list[Entry]:
    """按编号取条目；有一个不存在就报错。"""
    out: list[Entry] = []
    for number in numbers:
        if (entry := known.get(number)) is None:
            raise NotFound(f"条目 #{number} 不存在", code="ENTRY_NOT_FOUND", number=number)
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

    # ── 主题

    async def catalog(self, inst: MemoryInstance) -> list[Topic]:
        rows = await self._session.scalars(
            select(Topic)
            .where(Topic.instance_uuid == inst.uuid, Topic.status == "active")
            .order_by(Topic.id)
        )
        return list(rows)

    async def all_topics(self, inst: MemoryInstance) -> list[Topic]:
        """含已拆分、已删除的（一个人几十个），先建的在前。"""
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
        """有效主题；不存在 / 已拆分时报错并带上当前主题目录（§3.6）。"""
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
            f"主题 {code} 已被{'拆分' if gone.status == 'split' else '删除'}",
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
        """主题 uuid → (有效条目数, 字符数)；没有条目的不在里面。"""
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

    # ── 条目

    async def entry(self, inst: MemoryInstance, number: int) -> Entry:
        [entry] = await self.entries(inst, [number])
        return entry

    async def entries(self, inst: MemoryInstance, numbers: Iterable[int]) -> list[Entry]:
        """这些编号的条目（去重，按给的顺序），一次查完；有一个不存在就报错。"""
        wanted = list(dict.fromkeys(numbers))
        if not wanted:
            return []
        rows = await self._session.scalars(
            select(Entry).where(Entry.instance_uuid == inst.uuid, Entry.number.in_(wanted))
        )
        return pick({e.number: e for e in rows}, wanted)

    async def active_entries(self, topics: Iterable[Topic]) -> dict[UUID, list[Entry]]:
        """主题 uuid → 有效条目（按编号排）；没有条目的主题不在里面。"""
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
        """编号 → 条目：给出的条目，加上沿取代关系能走到的全部条目。递归查询，一次查完。

        both_ways：前驱也要（整条取代链）；默认只往后继走。
        """
        mine = Entry.instance_uuid == inst.uuid
        link = (
            select(Entry.number, Entry.superseded_by)
            .where(mine, Entry.number.in_(list(numbers)))
            .cte("link", recursive=True)
        )
        step: Any = Entry.number == link.c.superseded_by
        if both_ways:
            step = sa.or_(step, Entry.superseded_by == link.c.number)
        # ★ union（去重）而不是 union_all：取代关系万一成环，也不会一直递归下去
        link = link.union(select(Entry.number, Entry.superseded_by).join(link, step).where(mine))
        rows = await self._session.scalars(
            select(Entry).where(mine, Entry.number.in_(select(link.c.number)))
        )
        return {e.number: e for e in rows}

    async def search(
        self, inst: MemoryInstance, want: EntryFilter
    ) -> tuple[list[tuple[Entry, str]], int]:
        """[(条目, 所在主题的编码)]，编号大的在前；第二项是符合条件的总数。"""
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

    # ── 彻底删除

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
    return NotFound(f"主题 {code} 不存在", code="TOPIC_NOT_FOUND", topic=code, catalog=catalog)
