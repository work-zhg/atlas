from __future__ import annotations

from datetime import datetime
from uuid import UUID

from atlas_base import utcnow, uuid7
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from .model import ClosedTenant, Outlet, OutletStatus, account_name, database_name

__all__ = ["ClosedTenants", "OutletRepository"]

_TENANT_LOCK = 0x64706F


class OutletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, tenant_uuid: UUID, *, wait: bool) -> bool:
        params = {"k": _TENANT_LOCK, "t": tenant_uuid.int % (1 << 31)}
        if wait:
            await self.session.execute(text("SELECT pg_advisory_xact_lock(:k, :t)"), params)
            return True
        return bool(
            await self.session.scalar(text("SELECT pg_try_advisory_xact_lock(:k, :t)"), params)
        )

    async def get(self, tenant_uuid: UUID) -> Outlet | None:
        return await self.session.scalar(select(Outlet).where(Outlet.tenant_uuid == tenant_uuid))

    async def begin(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        await self.session.execute(
            insert(Outlet)
            .values(
                outlet_uuid=uuid7(),
                tenant_uuid=tenant_uuid,
                db_name=database_name(tenant_uuid),
                account=account_name(tenant_uuid),
                status=OutletStatus.OPENING.value,
                views_version="",
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[Outlet.tenant_uuid],
                set_={"status": OutletStatus.OPENING.value, "updated_at": now},
            )
        )

    async def opened(self, tenant_uuid: UUID, *, version: str, connection_uuid: UUID) -> None:
        now = utcnow()
        await self.session.execute(
            update(Outlet)
            .where(Outlet.tenant_uuid == tenant_uuid)
            .values(
                status=OutletStatus.OPEN.value,
                views_version=version,
                connection_uuid=connection_uuid,
                registered_at=now,
                updated_at=now,
            )
        )

    async def views_applied(self, tenant_uuid: UUID, version: str) -> None:
        await self.session.execute(
            update(Outlet)
            .where(Outlet.tenant_uuid == tenant_uuid)
            .values(views_version=version, updated_at=utcnow())
        )

    async def alert_registered(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        await self.session.execute(
            update(Outlet)
            .where(Outlet.tenant_uuid == tenant_uuid)
            .values(alert_registered_at=now, updated_at=now)
        )

    async def closing(self, tenant_uuid: UUID) -> None:
        await self.session.execute(
            update(Outlet)
            .where(Outlet.tenant_uuid == tenant_uuid)
            .values(status=OutletStatus.CLOSING.value, updated_at=utcnow())
        )

    async def stale(
        self, version: str, limit: int, *, alerts: bool
    ) -> list[tuple[UUID, OutletStatus]]:
        behind = (Outlet.status == OutletStatus.OPENING.value) | (Outlet.views_version != version)
        if alerts:
            behind |= Outlet.alert_registered_at.is_(None)
        rows = await self.session.execute(
            select(Outlet.tenant_uuid, Outlet.status)
            .where(Outlet.status != OutletStatus.CLOSING.value, behind)
            .order_by(Outlet.updated_at)
            .limit(limit)
        )
        return [(t, OutletStatus(s)) for t, s in rows]


class ClosedTenants:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        async with self._sessions() as s, s.begin():
            await s.execute(
                insert(ClosedTenant)
                .values(
                    tenant_uuid=tenant_uuid,
                    closed_at=now,
                    purge_cursor="",
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=[ClosedTenant.tenant_uuid])
            )

    async def all(self) -> list[UUID]:
        async with self._sessions() as s:
            return [*await s.scalars(select(ClosedTenant.tenant_uuid).order_by(ClosedTenant.id))]

    async def get(self, tenant_uuid: UUID) -> ClosedTenant | None:
        async with self._sessions() as s:
            return await s.scalar(
                select(ClosedTenant).where(ClosedTenant.tenant_uuid == tenant_uuid)
            )

    async def progressed(self, tenant_uuid: UUID, cursor: str, *, done: bool) -> None:
        now = utcnow()
        values: dict[str, object] = {"purge_cursor": "" if done else cursor, "updated_at": now}
        if done:
            values["purged_at"] = now
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(ClosedTenant).where(ClosedTenant.tenant_uuid == tenant_uuid).values(**values)
            )

    async def to_sweep(self, purged_before: datetime, limit: int) -> list[UUID]:
        async with self._sessions() as s:
            return [
                *await s.scalars(
                    select(ClosedTenant.tenant_uuid)
                    .where(ClosedTenant.purged_at < purged_before, ClosedTenant.swept_at.is_(None))
                    .order_by(ClosedTenant.id)
                    .limit(limit)
                )
            ]

    async def swept(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(ClosedTenant)
                .where(ClosedTenant.tenant_uuid == tenant_uuid)
                .values(swept_at=now, updated_at=now)
            )
