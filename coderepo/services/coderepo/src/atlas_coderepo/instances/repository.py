"""InstanceRepository：读写表 cr_instance（按当前租户自动过滤）；保存时比对行版本号。"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.types import utcnow
from .model import Health, Instance

__all__ = ["InstanceRepository"]


class InstanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, instance_uuid: UUID) -> Instance | None:
        return await self.session.scalar(
            select(Instance).where(Instance.instance_uuid == instance_uuid)
        )

    async def many(self, instance_uuids: Collection[UUID]) -> dict[UUID, Instance]:
        if not instance_uuids:
            return {}
        rows = await self.session.scalars(
            select(Instance).where(Instance.instance_uuid.in_(instance_uuids))
        )
        return {i.instance_uuid: i for i in rows}

    async def list(self) -> list[Instance]:
        return list(await self.session.scalars(select(Instance).order_by(Instance.id)))

    async def by_url(self, base_url: str) -> Instance | None:
        return await self.session.scalar(select(Instance).where(Instance.base_url == base_url))

    def add(self, instance: Instance) -> None:
        self.session.add(instance)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, instance: Instance) -> None:
        await self.session.delete(instance)
        await self.session.flush()

    async def set_health(self, instance_uuid: UUID, health: Health, reason: str | None) -> None:
        """不动行版本号：连接状态由每次调用回报，不和管理员改设置抢。"""
        values: dict[str, object] = {"health": health.value, "health_reason": reason}
        values["health_since"] = None if health is Health.OK else utcnow()
        stmt = update(Instance).where(Instance.instance_uuid == instance_uuid)
        if health is not Health.OK:
            # 已经是这个状态就不改「从什么时候开始」
            stmt = stmt.where(Instance.health != health.value)
        await self.session.execute(
            stmt.values(**values).execution_options(synchronize_session=False)
        )
