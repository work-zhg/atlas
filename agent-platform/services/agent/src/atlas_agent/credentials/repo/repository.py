"""KeyRegistrationRepository：读写 credential_repo_key（按租户自动过滤）。"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.models import KeyRegistration

__all__ = ["DELETE_PENDING", "FAILED", "REGISTERED", "KeyRegistrationRepository"]

REGISTERED = "registered"
FAILED = "failed"
DELETE_PENDING = "delete_pending"


class KeyRegistrationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, registration_uuid: UUID) -> KeyRegistration | None:
        return await self._session.scalar(
            select(KeyRegistration).where(KeyRegistration.registration_uuid == registration_uuid)
        )

    async def of_credential(self, credential_uuid: UUID) -> list[KeyRegistration]:
        stmt = (
            select(KeyRegistration)
            .where(KeyRegistration.credential_uuid == credential_uuid)
            .order_by(KeyRegistration.id)
        )
        return list((await self._session.scalars(stmt)).all())

    async def of_credentials(self, ids: Iterable[UUID]) -> dict[UUID, list[KeyRegistration]]:
        wanted = list(ids)
        out: dict[UUID, list[KeyRegistration]] = {i: [] for i in wanted}
        if not wanted:
            return out
        stmt = (
            select(KeyRegistration)
            .where(KeyRegistration.credential_uuid.in_(wanted))
            .order_by(KeyRegistration.id)
        )
        for row in (await self._session.scalars(stmt)).all():
            out[row.credential_uuid].append(row)
        return out

    async def at(
        self, credential_uuid: UUID, version: int, instance_id: str
    ) -> KeyRegistration | None:
        return await self._session.scalar(
            select(KeyRegistration).where(
                KeyRegistration.credential_uuid == credential_uuid,
                KeyRegistration.version == version,
                KeyRegistration.instance_id == instance_id,
            )
        )

    async def pending(self, limit: int = 200) -> list[KeyRegistration]:
        stmt = (
            select(KeyRegistration)
            .where(KeyRegistration.state == DELETE_PENDING)
            .order_by(KeyRegistration.updated_at)
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())

    def add(self, row: KeyRegistration) -> None:
        self._session.add(row)

    async def remove(self, row: KeyRegistration) -> None:
        await self._session.execute(delete(KeyRegistration).where(KeyRegistration.id == row.id))

    async def flush(self) -> None:
        await self._session.flush()
