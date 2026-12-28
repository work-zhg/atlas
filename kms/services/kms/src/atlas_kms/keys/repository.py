from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .model import Key, KeyStatus, KeyVersion, VersionState

__all__ = ["KeyRepository"]


class KeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def by_code(self, code: str) -> Key | None:
        return await self.session.scalar(select(Key).where(Key.code == code))

    async def by_codes(self, codes: Iterable[str]) -> dict[str, Key]:
        wanted = set(codes)
        if not wanted:
            return {}
        rows = await self.session.scalars(select(Key).where(Key.code.in_(wanted)))
        return {key.code: key for key in rows}

    async def by_uuid(self, key_uuid: UUID, *, lock: bool = False) -> Key | None:
        stmt = select(Key).where(Key.key_uuid == key_uuid)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return await self.session.scalar(stmt)

    async def all(self) -> list[Key]:
        return list(await self.session.scalars(select(Key).order_by(Key.code)))

    async def codes(self) -> list[str]:
        return list(await self.session.scalars(select(Key.code).order_by(Key.code)))

    def add(self, key: Key) -> None:
        self.session.add(key)

    async def due_for_rotation(self, cutoff: datetime) -> list[UUID]:
        stmt = (
            select(Key.key_uuid)
            .join(
                KeyVersion,
                and_(
                    KeyVersion.key_uuid == Key.key_uuid, KeyVersion.version == Key.primary_version
                ),
            )
            .where(Key.status == KeyStatus.ENABLED.value, KeyVersion.created_at <= cutoff)
        )
        return list(await self.session.scalars(stmt))

    async def due_for_destroy(self, now: datetime) -> list[tuple[UUID, int]]:
        stmt = select(KeyVersion.key_uuid, KeyVersion.version).where(
            KeyVersion.state == VersionState.PENDING_DESTROY.value, KeyVersion.destroy_after <= now
        )
        return [(k, v) for k, v in (await self.session.execute(stmt)).all()]

    async def mark_destroyed(self, key_uuid: UUID, version: int, now: datetime) -> bool:
        res = await self.session.execute(
            update(KeyVersion)
            .where(
                KeyVersion.key_uuid == key_uuid,
                KeyVersion.version == version,
                KeyVersion.state == VersionState.PENDING_DESTROY.value,
                KeyVersion.destroy_after <= now,
            )
            .values(state=VersionState.DESTROYED.value, destroyed_at=now, state_changed_at=now)
            .execution_options(synchronize_session=False)
        )
        return bool(affected(res))
