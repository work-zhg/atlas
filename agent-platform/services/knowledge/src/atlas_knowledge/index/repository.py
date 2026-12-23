"""IndexRepository：读写索引版本，和重建时要按进度读的文档、分段（c4-model/knowledge/code-index.html）。"""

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

    # ───────────────────────────── 索引版本

    async def version(self, version_uuid: UUID) -> IndexVersion | None:
        return await self._s.scalar(select(IndexVersion).where(IndexVersion.uuid == version_uuid))

    async def history(self, dataset_uuid: UUID) -> list[IndexVersion]:
        """新的在前，含已删除 collection 的。"""
        return list(
            await self._s.scalars(
                select(IndexVersion)
                .where(IndexVersion.dataset_uuid == dataset_uuid)
                .order_by(IndexVersion.version.desc())
            )
        )

    async def active(self, dataset_uuids: Collection[UUID]) -> dict[UUID, IndexVersion]:
        """库 → 它的 active 版本。"""
        if not dataset_uuids:
            return {}
        rows = await self._s.scalars(
            select(IndexVersion).where(
                IndexVersion.dataset_uuid.in_(dataset_uuids), IndexVersion.status == "active"
            )
        )
        return {v.dataset_uuid: v for v in rows}

    async def live(self, dataset_uuid: UUID) -> list[IndexVersion]:
        """collection 还在的版本，active 在前。"""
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
        """正在构建的；不给库 = 全部（巡检用，跨租户时调用方在系统范围里）。"""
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

    # ───────────────────────────── 重建时读的

    async def dataset(self, dataset_uuid: UUID) -> Dataset | None:
        return await self._s.scalar(select(Dataset).where(Dataset.uuid == dataset_uuid))

    async def document(self, document_uuid: UUID) -> Document | None:
        return await self._s.scalar(select(Document).where(Document.uuid == document_uuid))

    async def documents_after(
        self, dataset_uuid: UUID, cursor: int, limit: int
    ) -> list[tuple[int, UUID]]:
        """已完成的文档按 id 顺序，从 cursor 之后取一批 → [(id, uuid)]。"""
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
        """正在向量化的，加上没完成却已有分段写过向量的（暂停、失败、排队中的续跑）。"""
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
        """按先后；done_only：只取已写过向量的。"""
        stmt = select(Segment).where(Segment.document_uuid == document_uuid)
        if done_only:
            stmt = stmt.where(Segment.status == "completed")
        return (await self._s.scalars(stmt.order_by(Segment.position))).all()

    async def point_ids(self, dataset_uuid: UUID) -> set[str]:
        """库里分段、子块对应的全部 point：collection 里多出来的就是孤儿。"""
        out: set[str] = set()
        for model in (Segment, ChildChunk):
            rows = await self._s.scalars(
                select(model.index_node_id).where(  # type: ignore[attr-defined]
                    model.dataset_uuid == dataset_uuid,  # type: ignore[attr-defined]
                    model.index_node_id.is_not(None),  # type: ignore[attr-defined]
                )
            )
            out |= {str(x) for x in rows}
        return out

    # ───────────────────────────── 文档向量缓存（全局表，不分租户）

    async def cached(self, provider: str, model: str, hashes: Collection[str]) -> dict[str, bytes]:
        """{文本哈希: 存的向量}；没有的不在里面。"""
        rows = await self._s.execute(
            select(EmbeddingCache.text_hash, EmbeddingCache.embedding).where(
                EmbeddingCache.provider == provider,
                EmbeddingCache.model == model,
                EmbeddingCache.text_hash.in_(hashes),
            )
        )
        return {h: raw for h, raw in rows}

    async def put_cache(self, provider: str, model: str, vectors: Mapping[str, bytes]) -> None:
        """别的任务已经写过的跳过。"""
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
