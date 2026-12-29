from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import ManagedRepo

__all__ = ["RepoRepository"]


class RepoRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def of_app(self, app: str, app_keys: Collection[str]) -> dict[str, ManagedRepo]:
        if not app_keys:
            return {}
        rows = await self.session.scalars(
            select(ManagedRepo).where(ManagedRepo.app == app, ManagedRepo.app_key.in_(app_keys))
        )
        return {r.app_key: r for r in rows}

    async def at(self, instance_uuid: UUID, path: str) -> ManagedRepo | None:
        return await self.session.scalar(
            select(ManagedRepo).where(
                ManagedRepo.instance_uuid == instance_uuid, ManagedRepo.path == path
            )
        )

    def add(self, row: ManagedRepo) -> None:
        self.session.add(row)

    async def delete(self, row: ManagedRepo) -> None:
        await self.session.delete(row)
        await self.session.flush()

    async def delete_instance(self, instance_uuid: UUID) -> int:
        result = await self.session.execute(
            delete(ManagedRepo).where(ManagedRepo.instance_uuid == instance_uuid)
        )
        return affected(result)
