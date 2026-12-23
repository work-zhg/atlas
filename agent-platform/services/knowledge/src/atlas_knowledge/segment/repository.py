"""SegmentRepository：读写分段、子块、处理规则三张表（c4-model/knowledge/code-segment.html）。"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ChildChunk, ProcessRule, Segment

__all__ = ["SegmentRepository"]


class SegmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ───────────────────────────── 分段

    async def get(self, document_uuid: UUID, segment_uuid: UUID) -> Segment | None:
        return await self._s.scalar(
            select(Segment).where(
                Segment.uuid == segment_uuid, Segment.document_uuid == document_uuid
            )
        )

    async def many(self, segment_uuids: Collection[UUID]) -> dict[UUID, Segment]:
        rows = await self._s.scalars(select(Segment).where(Segment.uuid.in_(segment_uuids)))
        return {s.uuid: s for s in rows}

    async def by_document(
        self,
        document_uuid: UUID,
        *,
        keyword: str | None = None,
        enabled: bool | None = None,
        page: int,
        limit: int,
    ) -> tuple[list[Segment], int]:
        """按在文档里的先后 → (这一页, 总数)。"""
        where = [Segment.document_uuid == document_uuid]
        if keyword:
            where.append(Segment.content.ilike(f"%{keyword.strip()}%"))
        if enabled is not None:
            where.append(Segment.enabled.is_(enabled))
        total = await self._s.scalar(select(func.count()).select_from(Segment).where(*where))
        rows = await self._s.scalars(
            select(Segment)
            .where(*where)
            .order_by(Segment.position)
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows), int(total or 0)

    async def unindexed(self, document_uuid: UUID, limit: int) -> list[Segment]:
        """还没写进向量索引的，按先后取一批（入库断点续跑就靠它）。"""
        return list(
            await self._s.scalars(
                select(Segment)
                .where(Segment.document_uuid == document_uuid, Segment.status != "completed")
                .order_by(Segment.position)
                .limit(limit)
            )
        )

    async def last_position(self, document_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.max(Segment.position)).where(Segment.document_uuid == document_uuid)
        )
        return int(n or 0)

    async def word_count(self, document_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.sum(Segment.word_count)).where(Segment.document_uuid == document_uuid)
        )
        return int(n or 0)

    async def add(self, row: Segment | ChildChunk) -> None:
        self._s.add(row)
        await self._s.flush()

    async def replace(
        self, document_uuid: UUID, rows: Iterable[tuple[Segment, list[ChildChunk]]]
    ) -> None:
        """整份换掉一个文档的分段和子块（入库、重新分段）。"""
        await self.delete_of_documents([document_uuid])
        for segment, children in rows:
            self._s.add(segment)
            self._s.add_all(children)

    async def delete_of_documents(self, document_uuids: Collection[UUID]) -> None:
        for model in (ChildChunk, Segment):
            await self._s.execute(delete(model).where(model.document_uuid.in_(document_uuids)))  # type: ignore[attr-defined]

    # ───────────────────────────── 子块

    async def children(self, segment_uuids: Collection[UUID]) -> dict[UUID, list[ChildChunk]]:
        """{分段: 它的子块，按先后}；没有子块的不在里面。"""
        rows = await self._s.scalars(
            select(ChildChunk)
            .where(ChildChunk.segment_uuid.in_(segment_uuids))
            .order_by(ChildChunk.position)
        )
        out: dict[UUID, list[ChildChunk]] = {}
        for c in rows:
            out.setdefault(c.segment_uuid, []).append(c)
        return out

    async def child(self, segment_uuid: UUID, child_uuid: UUID) -> ChildChunk | None:
        return await self._s.scalar(
            select(ChildChunk).where(
                ChildChunk.uuid == child_uuid, ChildChunk.segment_uuid == segment_uuid
            )
        )

    async def last_child_position(self, segment_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.max(ChildChunk.position)).where(ChildChunk.segment_uuid == segment_uuid)
        )
        return int(n or 0)

    async def replace_children(self, segment_uuid: UUID, children: Iterable[ChildChunk]) -> None:
        await self._s.execute(delete(ChildChunk).where(ChildChunk.segment_uuid == segment_uuid))
        self._s.add_all(children)
        await self._s.flush()

    async def delete_child(self, child: ChildChunk) -> None:
        await self._s.delete(child)
        await self._s.flush()

    # ───────────────────────────── 处理规则、删库

    async def rule(self, rule_uuid: UUID | None) -> ProcessRule | None:
        return await self._s.scalar(select(ProcessRule).where(ProcessRule.uuid == rule_uuid))

    async def add_rule(self, rule: ProcessRule) -> None:
        self._s.add(rule)
        await self._s.flush()

    async def purge(self, dataset_uuid: UUID) -> None:
        """删库：这个库的子块、分段和处理规则。"""
        for model in (ChildChunk, Segment, ProcessRule):
            await self._s.execute(delete(model).where(model.dataset_uuid == dataset_uuid))  # type: ignore[attr-defined]
