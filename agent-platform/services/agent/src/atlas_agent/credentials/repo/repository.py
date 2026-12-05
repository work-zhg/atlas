"""KeyRegistrationRepository：读写 credential_repo_key（按租户自动过滤）。"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.models import CredentialRepoKey

__all__ = ["DELETE_PENDING", "FAILED", "REGISTERED", "KeyRegistrationRepository"]

REGISTERED = "registered"
FAILED = "failed"
DELETE_PENDING = "delete_pending"


class KeyRegistrationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, registration_uuid: UUID) -> CredentialRepoKey | None:
        return await self._session.scalar(
            select(CredentialRepoKey).where(
                CredentialRepoKey.registration_uuid == registration_uuid
            )
        )

    async def of_credential(self, credential_uuid: UUID) -> list[CredentialRepoKey]:
        stmt = (
            select(CredentialRepoKey)
            .where(CredentialRepoKey.credential_uuid == credential_uuid)
            .order_by(CredentialRepoKey.id)
        )
        return list((await self._session.scalars(stmt)).all())

    async def of_credentials(self, ids: Iterable[UUID]) -> dict[UUID, list[CredentialRepoKey]]:
        wanted = list(ids)
        out: dict[UUID, list[CredentialRepoKey]] = {i: [] for i in wanted}
        if not wanted:
            return out
        stmt = (
            select(CredentialRepoKey)
            .where(CredentialRepoKey.credential_uuid.in_(wanted))
            .order_by(CredentialRepoKey.id)
        )
        for row in (await self._session.scalars(stmt)).all():
            out[row.credential_uuid].append(row)
        return out

    async def at(
        self, credential_uuid: UUID, version: int, instance_id: str
    ) -> CredentialRepoKey | None:
        return await self._session.scalar(
            select(CredentialRepoKey).where(
                CredentialRepoKey.credential_uuid == credential_uuid,
                CredentialRepoKey.version == version,
                CredentialRepoKey.instance_id == instance_id,
            )
        )

    async def pending(self, limit: int = 200) -> list[CredentialRepoKey]:
        stmt = (
            select(CredentialRepoKey)
            .where(CredentialRepoKey.state == DELETE_PENDING)
            .order_by(CredentialRepoKey.updated_at)
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())

    def add(self, row: CredentialRepoKey) -> None:
        self._session.add(row)

    async def remove(self, row: CredentialRepoKey) -> None:
        await self._session.execute(delete(CredentialRepoKey).where(CredentialRepoKey.id == row.id))

    async def flush(self) -> None:
        await self._session.flush()
