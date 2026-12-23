"""MarketRepository：读写流程市场的三张表（市场模板、发布版、拷贝记录）。不按租户过滤。"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import MarketCopy, MarketTemplate, MarketVersion

__all__ = ["MarketRepository"]


class MarketRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: MarketTemplate | MarketVersion) -> None:
        self._session.add(row)

    async def flush(self) -> None:
        await self._session.flush()

    async def get(self, template_uuid: UUID) -> MarketTemplate | None:
        return await self._session.scalar(
            select(MarketTemplate).where(MarketTemplate.uuid == template_uuid)
        )

    async def by_name(self, name: str, *, exclude: UUID | None = None) -> UUID | None:
        stmt = select(MarketTemplate.uuid).where(MarketTemplate.name == name)
        if exclude:
            stmt = stmt.where(MarketTemplate.uuid != exclude)
        return await self._session.scalar(stmt)

    async def listed(self, category: str | None, *, everything: bool) -> list[MarketTemplate]:
        """上架的；everything = 连草稿、下架的。"""
        stmt = select(MarketTemplate).order_by(MarketTemplate.id)
        if not everything:
            stmt = stmt.where(MarketTemplate.status == "listed")
        if category:
            stmt = stmt.where(MarketTemplate.category == category)
        return list(await self._session.scalars(stmt))

    async def version(self, template_uuid: UUID, version: int) -> MarketVersion | None:
        return await self._session.scalar(
            select(MarketVersion).where(
                MarketVersion.market_template_uuid == template_uuid,
                MarketVersion.version == version,
            )
        )

    # ───────────────────────────── 拷贝记录

    def add_copy(self, copy: MarketCopy) -> None:
        self._session.add(copy)

    async def count_copies(self, template_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        """{市场模板: （拷贝次数，租户数）}；没人拷过的是 (0, 0)。"""
        out = dict.fromkeys(template_uuids, (0, 0))
        if out:
            rows = await self._session.execute(
                select(
                    MarketCopy.market_template_uuid,
                    func.count(),
                    func.count(func.distinct(MarketCopy.tenant_uuid)),
                )
                .where(MarketCopy.market_template_uuid.in_(template_uuids))
                .group_by(MarketCopy.market_template_uuid)
            )
            out.update({uid: (int(copies), int(tenants)) for uid, copies, tenants in rows})
        return out
