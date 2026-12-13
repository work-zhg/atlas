"""DatasetRepository：读写 rp_dataset、rp_dataset_field、rp_dataset_metric（按当前企业自动过滤）。

也是分析库领域扩展点 ConnectionUsage 的实现：某个分析库上有几个数据集。
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.types import utcnow
from .model import Dataset

__all__ = ["DatasetRepository", "DatasetUsage"]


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

    async def list(self) -> list[Dataset]:
        return list(await self.session.scalars(select(Dataset).order_by(Dataset.name)))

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
