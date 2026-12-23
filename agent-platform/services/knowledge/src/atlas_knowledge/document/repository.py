"""DocumentRepository：读写文档表（c4-model/knowledge/code-document.html）。

★ 「这个人看得到哪些库」由访问控制给出查询条件（Visibility.clause），这里原样放进查询。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import IN_PROGRESS, Dataset, Document, Segment

__all__ = ["DocumentRepository"]


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ───────────────────────────── 取

    async def get(self, document_uuid: UUID) -> Document | None:
        return await self._s.scalar(select(Document).where(Document.uuid == document_uuid))

    async def in_dataset(
        self, dataset_uuid: UUID, document_uuids: Collection[UUID]
    ) -> dict[UUID, Document]:
        """只取这个库里的；不在的不在结果里，由调用方决定怎么处理。"""
        rows = await self._s.scalars(
            select(Document).where(
                Document.dataset_uuid == dataset_uuid, Document.uuid.in_(document_uuids)
            )
        )
        return {d.uuid: d for d in rows}

    async def page(
        self, dataset_uuid: UUID, where: Collection[ColumnElement[bool]], *, page: int, limit: int
    ) -> tuple[list[Document], int]:
        """一个库的文档，后传的在前 → (这一页, 总数)。"""
        conds = [Document.dataset_uuid == dataset_uuid, *where]
        total = await self._s.scalar(select(func.count()).select_from(Document).where(*conds))
        rows = await self._s.scalars(
            select(Document)
            .where(*conds)
            .order_by(Document.position.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows), int(total or 0)

    async def search(
        self, visible: ColumnElement[bool], like: str, *, page: int, limit: int
    ) -> tuple[list[tuple[Document, Dataset]], int]:
        """在看得到的库里按文件名找现行版本，新上传的在前。like 已转义（转义符是反斜杠）。"""
        conds = [visible, Document.is_current.is_(True), Document.name.ilike(like, escape="\\")]
        total = await self._s.scalar(
            select(func.count())
            .select_from(Document)
            .join(Dataset, Dataset.uuid == Document.dataset_uuid)
            .where(*conds)
        )
        rows = await self._s.execute(
            select(Document, Dataset)
            .join(Dataset, Dataset.uuid == Document.dataset_uuid)
            .where(*conds)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return [(d, ds) for d, ds in rows], int(total or 0)

    async def batch(self, dataset_uuid: UUID, batch: str) -> list[Document]:
        return list(
            await self._s.scalars(
                select(Document)
                .where(Document.dataset_uuid == dataset_uuid, Document.batch == batch)
                .order_by(Document.position)
            )
        )

    async def ids(self, dataset_uuid: UUID) -> list[UUID]:
        return list(
            await self._s.scalars(
                select(Document.uuid).where(Document.dataset_uuid == dataset_uuid)
            )
        )

    async def in_progress(self) -> list[UUID]:
        """处在入库中间状态的（巡检用，跨租户时调用方在系统范围里）。"""
        return list(
            await self._s.scalars(
                select(Document.uuid).where(Document.indexing_status.in_(IN_PROGRESS))
            )
        )

    async def tenant_of(self, document_uuid: UUID) -> list[tuple[UUID, UUID]]:
        """[(文档, 它的租户)]；文档已删是空的。"""
        rows = await self._s.execute(
            select(Document.uuid, Document.tenant_uuid).where(Document.uuid == document_uuid)
        )
        return [(u, t) for u, t in rows]

    # ───────────────────────────── 统计

    async def count(self, dataset_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.count()).select_from(Document).where(Document.dataset_uuid == dataset_uuid)
        )
        return int(n or 0)

    async def last_position(self, dataset_uuid: UUID) -> int:
        n = await self._s.scalar(
            select(func.max(Document.position)).where(Document.dataset_uuid == dataset_uuid)
        )
        return int(n or 0)

    async def segment_counts(self, document_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        """文档 → (分段总数, 已完成数)。"""
        if not document_uuids:
            return {}
        rows = await self._s.execute(
            select(
                Segment.document_uuid,
                func.count(Segment.id),
                func.count(Segment.id).filter(Segment.status == "completed"),
            )
            .where(Segment.document_uuid.in_(document_uuids))
            .group_by(Segment.document_uuid)
        )
        return {u: (int(t), int(c)) for u, t, c in rows}

    # ───────────────────────────── 版本、重复

    async def current_names(self, dataset_uuid: UUID) -> list[tuple[UUID, str]]:
        rows = await self._s.execute(
            select(Document.uuid, Document.name).where(
                Document.dataset_uuid == dataset_uuid, Document.is_current.is_(True)
            )
        )
        return [(u, name) for u, name in rows]

    async def same_content(
        self, dataset_uuid: UUID, hashes: Collection[str]
    ) -> list[tuple[UUID, str, str, int]]:
        """原文件内容相同的现行文档 → [(文档, 名称, 内容哈希, 位置)]，按位置。"""
        rows = await self._s.execute(
            select(Document.uuid, Document.name, Document.content_hash, Document.position)
            .where(
                Document.dataset_uuid == dataset_uuid,
                Document.content_hash.in_(hashes),
                Document.is_current.is_(True),
            )
            .order_by(Document.position)
        )
        return [(u, name, h, pos) for u, name, h, pos in rows]

    async def current_in_groups(
        self, groups: Collection[UUID], *, exclude: Collection[UUID]
    ) -> list[Document]:
        """这些版本组里的当前版本，exclude 里的除外。"""
        return list(
            await self._s.scalars(
                select(Document).where(
                    Document.version_group.in_(groups),
                    Document.uuid.not_in(exclude),
                    Document.is_current.is_(True),
                )
            )
        )

    async def merge_groups(self, merged: Mapping[UUID, UUID]) -> None:
        """版本组合并：{并进来的组: 并到哪一组}。"""
        await self._s.execute(
            update(Document)
            .where(Document.version_group.in_(merged))
            .values(version_group=case(dict(merged), value=Document.version_group))
        )

    # ───────────────────────────── 写

    def add_all(self, docs: Collection[Document]) -> None:
        self._s.add_all(docs)

    async def set(self, document_uuid: UUID, values: Mapping[str, Any]) -> None:
        """文档已删就什么都不做。"""
        doc = await self.get(document_uuid)
        if doc is not None:
            for k, v in values.items():
                setattr(doc, k, v)

    async def delete(self, document_uuids: Collection[UUID]) -> None:
        await self._s.execute(delete(Document).where(Document.uuid.in_(document_uuids)))

    async def purge(self, dataset_uuid: UUID) -> None:
        await self._s.execute(delete(Document).where(Document.dataset_uuid == dataset_uuid))
