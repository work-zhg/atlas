"""SshKeyRepository：读写 ssh_key、ssh_key_event（按租户自动过滤）。

★ 改动先锁行（get(lock=True)）：停用、重新生成、重新核对可能同时被点，锁住再改；version 只在
  换私钥时加。
★ 一个主体一台主机一把由唯一约束兜底：并发新建时后到的在 flush 时失败（服务翻成 SshKeyExists）。
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.models import SshKey, SshKeyEvent
from .values import SshEndpoint

__all__ = ["SshKeyRepository"]


class SshKeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, key_uuid: UUID, *, lock: bool = False) -> SshKey | None:
        stmt = select(SshKey).where(SshKey.key_uuid == key_uuid)
        if lock:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def of_owner(self, owner_uuid: UUID) -> list[SshKey]:
        stmt = select(SshKey).where(SshKey.owner_uuid == owner_uuid).order_by(SshKey.created_at)
        return list((await self._session.scalars(stmt)).all())

    async def enabled_of(self, owner_uuid: UUID) -> list[SshKey]:
        stmt = (
            select(SshKey)
            .where(SshKey.owner_uuid == owner_uuid, SshKey.enabled.is_(True))
            .order_by(SshKey.created_at)
        )
        return list((await self._session.scalars(stmt)).all())

    async def at(self, owner_uuid: UUID, endpoint: SshEndpoint) -> SshKey | None:
        stmt = select(SshKey).where(
            SshKey.owner_uuid == owner_uuid,
            SshKey.host == endpoint.host,
            SshKey.port == endpoint.port,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    def add(self, key: SshKey) -> None:
        self._session.add(key)

    async def remove(self, key: SshKey) -> None:
        await self._session.execute(delete(SshKey).where(SshKey.key_uuid == key.key_uuid))

    def record(self, event: SshKeyEvent) -> None:
        self._session.add(event)

    async def events_of(self, owner_uuid: UUID, *, limit: int = 100) -> list[SshKeyEvent]:
        stmt = (
            select(SshKeyEvent)
            .where(SshKeyEvent.owner_uuid == owner_uuid)
            .order_by(SshKeyEvent.created_at.desc(), SshKeyEvent.id.desc())
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())

    async def flush(self) -> None:
        await self._session.flush()
