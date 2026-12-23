"""MaterialRepository：存取包过的材料（kms_key_material）。这里只见得到包过的，原文不经过它。"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from .models import KeyMaterial

__all__ = ["MaterialRepository"]


class MaterialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: KeyMaterial) -> None:
        self._session.add(row)

    async def flush(self) -> None:
        await self._session.flush()

    async def get(self, key_uuid: UUID, version: int) -> KeyMaterial | None:
        return await self._session.scalar(
            select(KeyMaterial).where(
                KeyMaterial.key_uuid == key_uuid, KeyMaterial.version == version
            )
        )

    async def many(self, versions: Collection[tuple[UUID, int]]) -> list[KeyMaterial]:
        return list(
            await self._session.scalars(
                select(KeyMaterial).where(
                    tuple_(KeyMaterial.key_uuid, KeyMaterial.version).in_(versions)
                )
            )
        )

    async def delete(self, key_uuid: UUID, version: int) -> None:
        await self._session.execute(
            delete(KeyMaterial).where(
                KeyMaterial.key_uuid == key_uuid, KeyMaterial.version == version
            )
        )

    async def batch_not_wrapped_by(self, root_id: str, limit: int) -> list[KeyMaterial]:
        """锁住一批不是这把根密钥包的；两个副本同时换根时各拿各的行（SKIP LOCKED）。"""
        return list(
            await self._session.scalars(
                select(KeyMaterial)
                .where(KeyMaterial.root_id != root_id)
                .order_by(KeyMaterial.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )

    async def count_by_root(self) -> dict[str, int]:
        rows = await self._session.execute(
            select(KeyMaterial.root_id, func.count()).group_by(KeyMaterial.root_id)
        )
        return {root_id: int(n) for root_id, n in rows.all()}
