from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import SystemReason, TenantOwned, TenantScope
from sqlalchemy import Index, Text, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..db.session import Sessions
from ..warehouse import Warehouse

__all__ = ["RetiredOutlet", "RetiredOutlets"]

KEEP = timedelta(days=1)


class RetiredOutlet(TenantOwned, Timestamps, Base):
    __tablename__ = "dp_outlet"
    __table_args__ = (Index("ix_dp_outlet_status", "status"),)

    id: Mapped[int] = pk()
    outlet_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    db_name: Mapped[str] = mapped_column(Text, nullable=False)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    views_version: Mapped[str] = mapped_column(Text, nullable=False, default="")
    connection_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    alert_registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class RetiredOutlets:
    def __init__(
        self, sessions: Sessions, warehouse: Warehouse, clock: Callable[[], datetime]
    ) -> None:
        self._sessions = sessions
        self._warehouse = warehouse
        self._clock = clock

    async def drop_all(self, limit: int) -> int:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                due = [
                    *await s.scalars(
                        select(RetiredOutlet.tenant_uuid)
                        .where(RetiredOutlet.updated_at < self._clock() - KEEP)
                        .order_by(RetiredOutlet.id)
                        .limit(limit)
                    )
                ]
        # 逐个：旧版本给每家企业开的库和账号，各删各的，删完就再也没有
        for tenant_uuid in due:
            await self.drop(tenant_uuid)
        return len(due)

    async def drop(self, tenant_uuid: UUID) -> None:
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as s, s.begin():
                found = await s.scalar(
                    select(RetiredOutlet)
                    .where(RetiredOutlet.tenant_uuid == tenant_uuid)
                    .with_for_update(skip_locked=True)
                )
                if found is None:
                    return
                await self._warehouse.drop_reader(found.account)
                await self._warehouse.drop_reader(f"alt_{tenant_uuid.hex}")
                await self._warehouse.drop_database(found.db_name)
                await s.execute(
                    delete(RetiredOutlet).where(RetiredOutlet.tenant_uuid == tenant_uuid)
                )
