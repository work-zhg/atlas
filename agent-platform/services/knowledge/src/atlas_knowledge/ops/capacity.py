from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_appconfig import AppConfig
from atlas_tenancy import TenantScope
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Document, TenantCapacity
from ..errors import Conflict
from ..i18n import t
from ..params import CONFIG_KEYS, DEFAULT_STORAGE_MB

__all__ = [
    "KnowledgeCapacity",
    "StorageQuotaExceeded",
    "TenantStorage",
]

MB = 1024 * 1024


class StorageQuotaExceeded(Conflict):
    pass


@dataclass(frozen=True)
class TenantStorage:
    tenant_uuid: UUID
    quota_bytes: int | None
    is_default: bool
    used_bytes: int


class KnowledgeCapacity:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.config = AppConfig(sessions, CONFIG_KEYS)

    async def default_bytes(self) -> int | None:
        mb = await self.config.get(DEFAULT_STORAGE_MB)
        return mb * MB if mb > 0 else None

    async def usage(self, session: AsyncSession) -> TenantStorage:
        row = await session.scalar(select(TenantCapacity))
        used = await session.scalar(select(func.coalesce(func.sum(Document.file_size), 0)))
        quota = row.storage_bytes if row is not None else await self.default_bytes()
        return TenantStorage(TenantScope.require(), quota, row is None, int(used or 0))

    @staticmethod
    async def used_of(session: AsyncSession, tenants: Sequence[UUID]) -> dict[UUID, int]:
        if not tenants:
            return {}
        rows = await session.execute(
            select(Document.tenant_uuid, func.sum(Document.file_size))
            .where(Document.tenant_uuid.in_(tenants))
            .group_by(Document.tenant_uuid)
        )
        return {t: int(n or 0) for t, n in rows}

    @staticmethod
    async def total_used(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.sum(Document.file_size))) or 0)

    @staticmethod
    async def custom_quotas(
        session: AsyncSession, *, limit: int, offset: int
    ) -> tuple[list[TenantCapacity], int]:
        total = await session.scalar(select(func.count(TenantCapacity.id)))
        rows = await session.scalars(
            select(TenantCapacity)
            .order_by(TenantCapacity.updated_at.desc(), TenantCapacity.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), int(total or 0)

    async def check(self, session: AsyncSession, incoming: int) -> None:
        u = await self.usage(session)
        if u.quota_bytes is not None and u.used_bytes + incoming > u.quota_bytes:
            raise StorageQuotaExceeded(
                t(
                    "quota.full",
                    used=_mb(u.used_bytes),
                    incoming=_mb(incoming),
                    quota=_mb(u.quota_bytes),
                ),
                used_bytes=u.used_bytes,
                quota_bytes=u.quota_bytes,
            )

    async def set_quota(self, session: AsyncSession, storage_bytes: int | None, *, by: str) -> None:
        row = await session.scalar(select(TenantCapacity))
        if row is None:
            row = TenantCapacity()
            session.add(row)
        row.storage_bytes = storage_bytes
        row.updated_by = by[:64]
        await session.flush()

    async def use_default(self, session: AsyncSession) -> None:
        row = await session.scalar(select(TenantCapacity))
        if row is not None:
            await session.delete(row)
            await session.flush()


def _mb(n: int) -> str:
    return f"{n / MB:.1f} MB"
