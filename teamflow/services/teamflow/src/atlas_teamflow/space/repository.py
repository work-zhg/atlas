from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import FlowSpace, SpaceStatus

__all__ = ["SpaceRepository"]


class SpaceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, space: FlowSpace) -> None:
        self._session.add(space)

    async def get(self, space_uuid: UUID) -> FlowSpace | None:
        return await self._session.scalar(select(FlowSpace).where(FlowSpace.uuid == space_uuid))

    async def of_tenant(self, limit: int) -> list[FlowSpace]:
        return list(
            await self._session.scalars(
                select(FlowSpace).where(FlowSpace.status != SpaceStatus.RELEASED).limit(limit)
            )
        )
