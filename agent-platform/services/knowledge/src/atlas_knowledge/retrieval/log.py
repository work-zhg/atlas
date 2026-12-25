from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import Text, cast, delete, distinct, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import QueryLog, Retrieval, Segment

__all__ = ["RetrievalLog"]


class RetrievalLog:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    def record(self, retrieval: Retrieval, per_dataset: Collection[QueryLog]) -> None:
        self._s.add(retrieval)
        self._s.add_all(per_dataset)

    async def get(self, retrieval_uuid: UUID) -> Retrieval | None:
        return await self._s.scalar(select(Retrieval).where(Retrieval.uuid == retrieval_uuid))

    async def queries(self, dataset_uuid: UUID, *, page: int, limit: int) -> list[QueryLog]:
        return list(
            await self._s.scalars(
                select(QueryLog)
                .where(QueryLog.dataset_uuid == dataset_uuid)
                .order_by(QueryLog.id.desc())
                .offset((page - 1) * limit)
                .limit(limit)
            )
        )

    async def hit_counts(
        self, dataset_uuid: UUID, segment_uuids: Collection[UUID]
    ) -> dict[str, int]:
        if not segment_uuids:
            return {}
        hit = func.jsonb_array_elements(Retrieval.results).table_valued("value").alias("hit")
        seg = hit.c.value.op("->>")("segment")
        rows = await self._s.execute(
            select(seg, func.count())
            .select_from(QueryLog)
            .join(Retrieval, Retrieval.uuid == QueryLog.retrieval_uuid)
            .join(hit, true())
            .where(
                QueryLog.dataset_uuid == dataset_uuid,
                QueryLog.hits > 0,
                seg.in_([str(u) for u in segment_uuids]),
            )
            .group_by(seg)
        )
        return {str(k): int(n) for k, n in rows}

    async def citations(
        self, dataset_uuid: UUID, document_uuid: UUID, *, since: datetime | None
    ) -> int:
        hit = func.jsonb_array_elements(Retrieval.results).table_valued("value").alias("hit")
        seg = hit.c.value.op("->>")("segment")
        own = select(cast(Segment.uuid, Text)).where(Segment.document_uuid == document_uuid)
        stmt = (
            select(func.count(distinct(Retrieval.id)))
            .select_from(QueryLog)
            .join(Retrieval, Retrieval.uuid == QueryLog.retrieval_uuid)
            .join(hit, true())
            .where(
                QueryLog.dataset_uuid == dataset_uuid,
                QueryLog.hits > 0,
                QueryLog.source != "hit_testing",
                seg.in_(own),
            )
        )
        if since is not None:
            stmt = stmt.where(QueryLog.created_at >= since)
        return int(await self._s.scalar(stmt) or 0)

    async def purge(self, dataset_uuid: UUID) -> None:
        mine = select(QueryLog.retrieval_uuid).where(
            QueryLog.dataset_uuid == dataset_uuid, QueryLog.retrieval_uuid.is_not(None)
        )
        await self._s.execute(
            delete(Retrieval)
            .where(Retrieval.uuid.in_(mine), Retrieval.dataset_uuids == [str(dataset_uuid)])
            .execution_options(synchronize_session=False)
        )
        await self._s.execute(delete(QueryLog).where(QueryLog.dataset_uuid == dataset_uuid))
