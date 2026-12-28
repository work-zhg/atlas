from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ChildChunk, ProcessRule, Segment

__all__ = ["SegmentRepository"]


class SegmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, document_uuid: UUID, segment_uuid: UUID) -> Segment | None:
        return await self._s.scalar(
            select(Segment).where(
                Segment.uuid == segment_uuid, Segment.document_uuid == document_uuid
            )
        )

    async def many(self, segment_uuids: Collection[UUID]) -> dict[UUID, Segment]:
        rows = await self._s.scalars(select(Segment).where(Segment.uuid.in_(segment_uuids)))
        return {s.uuid: s for s in rows}

    async def placed(self, segment_uuids: Collection[UUID]) -> Sequence[Row[Any]]:
        found = await self._s.execute(
            select(
                Segment.uuid,
                Segment.dataset_uuid,
                Segment.document_uuid,
                Segment.position,
                Segment.content,
                Segment.title_path,
                Segment.source_locator,
            ).where(Segment.uuid.in_(segment_uuids))
        )
        return found.all()

    async def by_document(
        self,
        document_uuid: UUID,
        *,
        keyword: str | None = None,
        enabled: bool | None = None,
        page: int,
        limit: int,
    ) -> tuple[list[Segment], int]:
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
        await self.delete_of_documents([document_uuid])
        for segment, children in rows:
            self._s.add(segment)
            self._s.add_all(children)

    async def delete_of_documents(self, document_uuids: Collection[UUID]) -> None:
        for model in (ChildChunk, Segment):
            await self._s.execute(delete(model).where(model.document_uuid.in_(document_uuids)))

    async def children(self, segment_uuids: Collection[UUID]) -> dict[UUID, list[ChildChunk]]:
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

    async def rule(self, rule_uuid: UUID | None) -> ProcessRule | None:
        return await self._s.scalar(select(ProcessRule).where(ProcessRule.uuid == rule_uuid))

    async def add_rule(self, rule: ProcessRule) -> None:
        self._s.add(rule)
        await self._s.flush()

    async def purge(self, dataset_uuid: UUID) -> None:
        for model in (ChildChunk, Segment, ProcessRule):
            await self._s.execute(delete(model).where(model.dataset_uuid == dataset_uuid))
