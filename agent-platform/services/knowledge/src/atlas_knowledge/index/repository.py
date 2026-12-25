from __future__ import annotations

from collections.abc import Collection, Mapping
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import (
    LIVE_INDEX_STATUSES,
    ChildChunk,
    Dataset,
    Document,
    EmbeddingCache,
    IndexingStatus,
    IndexVersion,
    Segment,
)

__all__ = ["IndexRepository"]


class IndexRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def version(self, version_uuid: UUID) -> IndexVersion | None:
        return await self._s.scalar(select(IndexVersion).where(IndexVersion.uuid == version_uuid))

    async def history(self, dataset_uuid: UUID) -> list[IndexVersion]:
        return list(
            await self._s.scalars(
                select(IndexVersion)
                .where(IndexVersion.dataset_uuid == dataset_uuid)
                .order_by(IndexVersion.version.desc())
            )
        )

    async def active(self, dataset_uuids: Collection[UUID]) -> dict[UUID, IndexVersion]:
        if not dataset_uuids:
            return {}
        rows = await self._s.scalars(
            select(IndexVersion).where(
                IndexVersion.dataset_uuid.in_(dataset_uuids), IndexVersion.status == "active"
            )
        )
        return {v.dataset_uuid: v for v in rows}

    async def live(self, dataset_uuid: UUID) -> list[IndexVersion]:
        rows = await self._s.scalars(
            select(IndexVersion)
            .where(
                IndexVersion.dataset_uuid == dataset_uuid,
                IndexVersion.status.in_(LIVE_INDEX_STATUSES),
            )
            .order_by(IndexVersion.version)
        )
        return sorted(rows, key=lambda v: v.status != "active")

    async def building(self, dataset_uuid: UUID | None = None) -> list[UUID]:
        stmt = select(IndexVersion.uuid).where(IndexVersion.status == "building")
        if dataset_uuid is not None:
            stmt = stmt.where(IndexVersion.dataset_uuid == dataset_uuid)
        return [u for u in await self._s.scalars(stmt)]

    async def last_number(self, dataset_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.max(IndexVersion.version)).where(IndexVersion.dataset_uuid == dataset_uuid)
        )
        return int(n or 0)

    async def tenant_of(self, version_uuid: UUID) -> UUID | None:
        return await self._s.scalar(
            select(IndexVersion.tenant_uuid).where(IndexVersion.uuid == version_uuid)
        )

    async def add(self, version: IndexVersion) -> None:
        self._s.add(version)
        await self._s.flush()

    async def purge(self, dataset_uuid: UUID) -> None:
        await self._s.execute(delete(IndexVersion).where(IndexVersion.dataset_uuid == dataset_uuid))

    async def dataset(self, dataset_uuid: UUID) -> Dataset | None:
        return await self._s.scalar(select(Dataset).where(Dataset.uuid == dataset_uuid))

    async def document(self, document_uuid: UUID) -> Document | None:
        return await self._s.scalar(select(Document).where(Document.uuid == document_uuid))

    async def documents_after(
        self, dataset_uuid: UUID, cursor: int, limit: int
    ) -> list[tuple[int, UUID]]:
        rows = await self._s.execute(
            select(Document.id, Document.uuid)
            .where(
                Document.dataset_uuid == dataset_uuid,
                Document.indexing_status == IndexingStatus.COMPLETED,
                Document.id > cursor,
            )
            .order_by(Document.id)
            .limit(limit)
        )
        return [(i, u) for i, u in rows]

    async def early_documents(self, dataset_uuid: UUID) -> list[UUID]:
        written = select(Segment.id).where(
            Segment.document_uuid == Document.uuid, Segment.status == "completed"
        )
        return [
            u
            for u in await self._s.scalars(
                select(Document.uuid).where(
                    Document.dataset_uuid == dataset_uuid,
                    Document.indexing_status != IndexingStatus.COMPLETED,
                    (Document.indexing_status == IndexingStatus.INDEXING) | written.exists(),
                )
            )
        ]

    async def document_statuses(self, document_uuids: Collection[UUID]) -> dict[str, str]:
        rows = await self._s.execute(
            select(Document.uuid, Document.indexing_status).where(Document.uuid.in_(document_uuids))
        )
        return {str(u): status for u, status in rows}

    async def segments(self, document_uuid: UUID, *, done_only: bool) -> Collection[Segment]:
        stmt = select(Segment).where(Segment.document_uuid == document_uuid)
        if done_only:
            stmt = stmt.where(Segment.status == "completed")
        return (await self._s.scalars(stmt.order_by(Segment.position))).all()

    async def point_ids(self, dataset_uuid: UUID) -> set[str]:
        out: set[str] = set()
        for model in (Segment, ChildChunk):
            rows = await self._s.scalars(
                select(model.index_node_id).where(
                    model.dataset_uuid == dataset_uuid,
                    model.index_node_id.is_not(None),
                )
            )
            out |= {str(x) for x in rows}
        return out

    async def cached(self, provider: str, model: str, hashes: Collection[str]) -> dict[str, bytes]:
        rows = await self._s.execute(
            select(EmbeddingCache.text_hash, EmbeddingCache.embedding).where(
                EmbeddingCache.provider == provider,
                EmbeddingCache.model == model,
                EmbeddingCache.text_hash.in_(hashes),
            )
        )
        return {h: raw for h, raw in rows}

    async def put_cache(self, provider: str, model: str, vectors: Mapping[str, bytes]) -> None:
        await self._s.execute(
            pg_insert(EmbeddingCache)
            .values(
                [
                    {"provider": provider, "model": model, "text_hash": h, "embedding": raw}
                    for h, raw in vectors.items()
                ]
            )
            .on_conflict_do_nothing(index_elements=["provider", "model", "text_hash"])
        )
