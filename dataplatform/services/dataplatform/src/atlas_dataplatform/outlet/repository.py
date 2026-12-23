"""OutletRepository、ClosedTenants：读写 dp_outlet、dp_closed_tenant。

★ dp_outlet 按企业分：进了某个企业就只看得到它的那一行（atlas_tenancy 自动过滤）；定时对账要看全部，
  在 SWEEP 系统范围里查。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from ..db.types import utcnow, uuid7
from .model import ClosedTenant, Outlet, OutletStatus, account_name, database_name

__all__ = ["ClosedTenants", "OutletRepository"]

#: 同一个企业的开通、补视图、关闭一个一个来：两次开通会各生成一个密码，登记的和设的可能对不上
_TENANT_LOCK = 0x64706F  # "dpo"


class OutletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, tenant_uuid: UUID, *, wait: bool) -> bool:
        """到事务结束为止。wait=False：别人正在做就不等。"""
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
        """先记一行「开通中」：做到一半断了，对账时看得到、会接着做。"""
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

    async def closing(self, tenant_uuid: UUID) -> None:
        await self.session.execute(
            update(Outlet)
            .where(Outlet.tenant_uuid == tenant_uuid)
            .values(status=OutletStatus.CLOSING.value, updated_at=utcnow())
        )

    async def stale(self, version: str, limit: int) -> list[tuple[UUID, OutletStatus]]:
        """开通到一半的，和视图不是最新一版的。"""
        rows = await self.session.execute(
            select(Outlet.tenant_uuid, Outlet.status)
            .where(
                Outlet.status != OutletStatus.CLOSING.value,
                (Outlet.status == OutletStatus.OPENING.value) | (Outlet.views_version != version),
            )
            .order_by(Outlet.updated_at)
            .limit(limit)
        )
        return [(t, OutletStatus(s)) for t, s in rows]


class ClosedTenants:
    """已关闭企业的名单。业务库可能还没删干净，之后同步遇到它们的行直接丢掉，对账时两边都不算。"""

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
        """清到哪张表了；done = 全部表都清过一遍。"""
        now = utcnow()
        values: dict[str, object] = {"purge_cursor": "" if done else cursor, "updated_at": now}
        if done:
            values["purged_at"] = now
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(ClosedTenant).where(ClosedTenant.tenant_uuid == tenant_uuid).values(**values)
            )

    async def to_sweep(self, purged_before: datetime, limit: int) -> list[UUID]:
        """清干净有一阵了、还没再清第二遍的。"""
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
