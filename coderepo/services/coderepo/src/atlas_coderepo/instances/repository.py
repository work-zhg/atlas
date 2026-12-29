from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from atlas_base import dump_text, utcnow
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .model import Health, Instance

__all__ = ["InstanceRepository"]

_CONNECTED = Instance.provided.is_(False)


class InstanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, instance_uuid: UUID) -> Instance | None:
        return await self.session.scalar(
            select(Instance).where(Instance.instance_uuid == instance_uuid, _CONNECTED)
        )

    async def reachable(self, instance_uuid: UUID) -> Instance | None:
        return await self.session.scalar(
            select(Instance).where(Instance.instance_uuid == instance_uuid)
        )

    async def many(self, instance_uuids: Collection[UUID]) -> dict[UUID, Instance]:
        if not instance_uuids:
            return {}
        rows = await self.session.scalars(
            select(Instance).where(Instance.instance_uuid.in_(instance_uuids), _CONNECTED)
        )
        return {i.instance_uuid: i for i in rows}

    async def list(self) -> list[Instance]:
        return list(
            await self.session.scalars(select(Instance).where(_CONNECTED).order_by(Instance.id))
        )

    async def by_url(self, base_url: str) -> Instance | None:
        return await self.session.scalar(
            select(Instance).where(Instance.base_url == base_url, _CONNECTED)
        )

    async def provided(self) -> Instance | None:
        return await self.session.scalar(select(Instance).where(Instance.provided.is_(True)))

    def add(self, instance: Instance) -> None:
        self.session.add(instance)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, instance: Instance) -> None:
        await self.session.delete(instance)
        await self.session.flush()

    async def set_health(self, instance_uuid: UUID, health: Health, reason: str | None) -> None:
        values: dict[str, object] = {"health": health.value, "health_reason": reason}
        values["health_reason_text"] = dump_text(reason)
        values["health_since"] = None if health is Health.OK else utcnow()
        stmt = update(Instance).where(Instance.instance_uuid == instance_uuid)
        if health is not Health.OK:
            stmt = stmt.where(Instance.health != health.value)
        await self.session.execute(
            stmt.values(**values).execution_options(synchronize_session=False)
        )
