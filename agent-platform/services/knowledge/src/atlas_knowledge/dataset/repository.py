from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset, Document, IndexingStatus, KnowledgeSet, MetadataField

__all__ = ["DatasetRepository"]


class DatasetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, dataset_uuid: UUID) -> Dataset | None:
        return await self._s.scalar(select(Dataset).where(Dataset.uuid == dataset_uuid))

    async def many(self, dataset_uuids: Collection[UUID]) -> dict[UUID, Dataset]:
        rows = await self._s.scalars(select(Dataset).where(Dataset.uuid.in_(dataset_uuids)))
        return {d.uuid: d for d in rows}

    async def add(self, dataset: Dataset) -> None:
        self._s.add(dataset)
        await self._s.flush()

    async def page(
        self,
        visible: ColumnElement[bool],
        *,
        set_uuid: UUID | None,
        keyword: str | None,
        page: int,
        limit: int,
    ) -> tuple[list[Dataset], int]:
        where = [visible]
        if set_uuid is not None:
            where.append(Dataset.set_uuid == set_uuid)
        if keyword:
            where.append(Dataset.name.ilike(f"%{keyword.strip()}%"))
        total = await self._s.scalar(select(func.count()).select_from(Dataset).where(*where))
        rows = await self._s.scalars(
            select(Dataset)
            .where(*where)
            .order_by(Dataset.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows), int(total or 0)

    async def visible(
        self,
        visible: ColumnElement[bool],
        *,
        uuids: Collection[UUID] | None = None,
        set_uuids: Collection[UUID] | None = None,
    ) -> list[Dataset]:
        stmt = select(Dataset).where(visible)
        if uuids is not None:
            stmt = stmt.where(Dataset.uuid.in_(uuids))
        if set_uuids is not None:
            stmt = stmt.where(Dataset.set_uuid.in_(set_uuids))
        return list(await self._s.scalars(stmt.order_by(Dataset.name)))

    async def delete(self, dataset: Dataset) -> None:
        await self._s.execute(
            delete(MetadataField).where(MetadataField.dataset_uuid == dataset.uuid)
        )
        await self._s.delete(dataset)
        await self._s.flush()

    async def stats(self, dataset_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        if not dataset_uuids:
            return {}
        rows = await self._s.execute(
            select(Document.dataset_uuid, func.count(), func.sum(Document.word_count))
            .where(Document.dataset_uuid.in_(dataset_uuids))
            .group_by(Document.dataset_uuid)
        )
        return {u: (int(c), int(w or 0)) for u, c, w in rows}

    async def current_documents(self, dataset_uuids: Collection[UUID]) -> dict[UUID, int]:
        if not dataset_uuids:
            return {}
        rows = await self._s.execute(
            select(Document.dataset_uuid, func.count())
            .where(Document.dataset_uuid.in_(dataset_uuids), Document.is_current.is_(True))
            .group_by(Document.dataset_uuid)
        )
        return {u: int(c) for u, c in rows}

    async def searchable(
        self, dataset_uuids: Collection[UUID]
    ) -> dict[UUID, tuple[int, datetime | None]]:
        if not dataset_uuids:
            return {}
        rows = await self._s.execute(
            select(Document.dataset_uuid, func.count(), func.max(Document.completed_at))
            .where(
                Document.dataset_uuid.in_(dataset_uuids),
                Document.indexing_status == IndexingStatus.COMPLETED,
                Document.enabled.is_(True),
                Document.archived.is_(False),
                Document.is_current.is_(True),
            )
            .group_by(Document.dataset_uuid)
        )
        return {u: (int(n), at) for u, n, at in rows}

    async def set(self, set_uuid: UUID) -> KnowledgeSet | None:
        return await self._s.scalar(select(KnowledgeSet).where(KnowledgeSet.uuid == set_uuid))

    async def sets(self, *, keyword: str | None = None) -> list[KnowledgeSet]:
        stmt = select(KnowledgeSet).order_by(KnowledgeSet.created_at.desc())
        if keyword:
            stmt = stmt.where(KnowledgeSet.name.ilike(f"%{keyword.strip()}%"))
        return list(await self._s.scalars(stmt))

    async def sets_by_uuid(self, uuids: Collection[UUID]) -> list[KnowledgeSet]:
        return list(
            await self._s.scalars(
                select(KnowledgeSet).where(KnowledgeSet.uuid.in_(uuids)).order_by(KnowledgeSet.name)
            )
        )

    async def count_in_set(self, set_uuid: UUID, visible: ColumnElement[bool] | None = None) -> int:
        stmt = select(func.count()).select_from(Dataset).where(Dataset.set_uuid == set_uuid)
        if visible is not None:
            stmt = stmt.where(visible)
        return int(await self._s.scalar(stmt) or 0)

    async def add_set(self, ks: KnowledgeSet) -> None:
        self._s.add(ks)
        await self._s.flush()

    async def delete_set(self, ks: KnowledgeSet) -> None:
        await self._s.delete(ks)
        await self._s.flush()

    async def fields(self, dataset_uuids: Collection[UUID]) -> list[MetadataField]:
        return list(
            await self._s.scalars(
                select(MetadataField)
                .where(MetadataField.dataset_uuid.in_(dataset_uuids))
                .order_by(MetadataField.id)
            )
        )

    async def add_field(self, field: MetadataField) -> None:
        self._s.add(field)
        await self._s.flush()

    async def drop_field(self, dataset_uuid: UUID, name: str) -> bool:
        res = await self._s.execute(
            delete(MetadataField).where(
                MetadataField.dataset_uuid == dataset_uuid, MetadataField.name == name
            )
        )
        return bool(affected(res))
