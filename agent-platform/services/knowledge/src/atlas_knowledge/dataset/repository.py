"""DatasetRepository：读写知识库、知识集、元数据字段三张表（c4-model/knowledge/code-dataset.html）。

★ 「这个人看得到哪些库」由访问控制给出查询条件（Visibility.clause），这里原样放进查询：先筛再分页，
  总数才对得上。
"""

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

    # ───────────────────────────── 知识库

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
        """看得到的库，新建的在前 → (这一页, 总数)。"""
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
        """看得到的全部，按名称；uuids、set_uuids：只在这些库、这些知识集里找，None = 不限。"""
        stmt = select(Dataset).where(visible)
        if uuids is not None:
            stmt = stmt.where(Dataset.uuid.in_(uuids))
        if set_uuids is not None:
            stmt = stmt.where(Dataset.set_uuid.in_(set_uuids))
        return list(await self._s.scalars(stmt.order_by(Dataset.name)))

    async def delete(self, dataset: Dataset) -> None:
        """连同它的元数据字段。"""
        await self._s.execute(
            delete(MetadataField).where(MetadataField.dataset_uuid == dataset.uuid)
        )
        await self._s.delete(dataset)
        await self._s.flush()

    # ───────────────────────────── 库里的文档数

    async def stats(self, dataset_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        """库 → (文档数, 总字数)，含旧版本；没有文档的不在结果里。"""
        if not dataset_uuids:
            return {}
        rows = await self._s.execute(
            select(Document.dataset_uuid, func.count(), func.sum(Document.word_count))
            .where(Document.dataset_uuid.in_(dataset_uuids))
            .group_by(Document.dataset_uuid)
        )
        return {u: (int(c), int(w or 0)) for u, c, w in rows}

    async def current_documents(self, dataset_uuids: Collection[UUID]) -> dict[UUID, int]:
        """库 → 当前版本的文档数：重新分段、上传新版本后，被取代的旧版本不算。"""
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
        """库 → (检索得到的文档数, 最近入库时间)：入库完成、启用、未归档、当前版本。"""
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

    # ───────────────────────────── 知识集

    async def set(self, set_uuid: UUID) -> KnowledgeSet | None:
        return await self._s.scalar(select(KnowledgeSet).where(KnowledgeSet.uuid == set_uuid))

    async def sets(self, *, keyword: str | None = None) -> list[KnowledgeSet]:
        """新建的在前。"""
        stmt = select(KnowledgeSet).order_by(KnowledgeSet.created_at.desc())
        if keyword:
            stmt = stmt.where(KnowledgeSet.name.ilike(f"%{keyword.strip()}%"))
        return list(await self._s.scalars(stmt))

    async def sets_by_uuid(self, uuids: Collection[UUID]) -> list[KnowledgeSet]:
        """按名称。"""
        return list(
            await self._s.scalars(
                select(KnowledgeSet).where(KnowledgeSet.uuid.in_(uuids)).order_by(KnowledgeSet.name)
            )
        )

    async def count_in_set(self, set_uuid: UUID, visible: ColumnElement[bool] | None = None) -> int:
        """知识集里有几个库；visible：只数看得到的。"""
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

    # ───────────────────────────── 元数据字段

    async def fields(self, dataset_uuids: Collection[UUID]) -> list[MetadataField]:
        """按定义先后。"""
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
