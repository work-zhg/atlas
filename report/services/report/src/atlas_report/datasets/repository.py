"""DatasetRepository：读写 rp_dataset、rp_dataset_field、rp_dataset_metric（按当前企业自动过滤）。

也是分析库领域扩展点 ConnectionUsage 的实现：某个分析库上有几个数据集。
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller, Visibility
from .model import Dataset

__all__ = ["DatasetFilter", "DatasetRepository", "DatasetUsage"]


@dataclass(frozen=True)
class DatasetFilter:
    """数据集列表的筛选条件，全部在库里过滤：翻页、总数才对得上。"""

    conn_uuid: UUID | None = None
    visibility: Visibility | None = None
    q: str = ""
    #: 只要这个人能看数据的：公开的，加上授权给 TA 的私有数据集
    readable_by: Caller | None = None

    def where(self) -> list[ColumnElement[bool]]:
        out: list[ColumnElement[bool]] = []
        if self.conn_uuid is not None:
            out.append(Dataset.conn_uuid == self.conn_uuid)
        if self.visibility is not None:
            out.append(Dataset.visibility == self.visibility.value)
        if needle := self.q.strip():
            out.append(
                or_(
                    Dataset.name.icontains(needle, autoescape=True),
                    Dataset.description.icontains(needle, autoescape=True),
                    Dataset.table_name.icontains(needle, autoescape=True),
                )
            )
        if self.readable_by is not None and not self.readable_by.snapshot.all_datasets:
            out.append(
                or_(
                    Dataset.visibility == Visibility.PUBLIC.value,
                    Dataset.dataset_uuid.in_(self.readable_by.snapshot.datasets),
                )
            )
        return out


class DatasetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, dataset_uuid: UUID) -> Dataset | None:
        return await self.session.scalar(
            select(Dataset).where(Dataset.dataset_uuid == dataset_uuid)
        )

    async def many(self, uuids: list[UUID]) -> list[Dataset]:
        if not uuids:
            return []
        return list(
            await self.session.scalars(select(Dataset).where(Dataset.dataset_uuid.in_(uuids)))
        )

    async def page(
        self, flt: DatasetFilter, *, newest: bool, offset: int, limit: int
    ) -> tuple[list[Dataset], int]:
        where = flt.where()
        order = (
            (Dataset.updated_at.desc(), Dataset.id.desc()) if newest else (Dataset.name, Dataset.id)
        )
        rows = await self.session.scalars(
            select(Dataset).where(*where).order_by(*order).offset(offset).limit(limit)
        )
        total = await self.session.scalar(select(func.count()).select_from(Dataset).where(*where))
        return list(rows), int(total or 0)

    async def per_connection(self) -> dict[UUID, int]:
        """每个分析库上有几个数据集；没有数据集的分析库不在结果里。"""
        rows = await self.session.execute(
            select(Dataset.conn_uuid, func.count()).group_by(Dataset.conn_uuid)
        )
        return {conn_uuid: n for conn_uuid, n in rows}

    async def by_name(self, name: str) -> Dataset | None:
        return await self.session.scalar(select(Dataset).where(Dataset.name == name))

    def add(self, ds: Dataset) -> None:
        self.session.add(ds)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, ds: Dataset) -> None:
        await self.session.delete(ds)
        await self.session.flush()

    async def record_schema(self, dataset_uuid: UUID, missing: list[str], added: list[str]) -> None:
        """核对结果：不动版本号，不和管理员的编辑抢。"""
        await self.session.execute(
            update(Dataset)
            .where(Dataset.dataset_uuid == dataset_uuid)
            .values(schema_missing=missing, schema_added=added, schema_checked_at=utcnow())
            .execution_options(synchronize_session=False)
        )

    async def count_on(self, conn_uuid: UUID) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).select_from(Dataset).where(Dataset.conn_uuid == conn_uuid)
            )
            or 0
        )


class DatasetUsage:
    """ConnectionUsage 的实现：删分析库前问还有几个数据集建在上面。"""

    async def datasets_on(self, session: AsyncSession, conn_uuid: UUID) -> int:
        return await DatasetRepository(session).count_on(conn_uuid)
