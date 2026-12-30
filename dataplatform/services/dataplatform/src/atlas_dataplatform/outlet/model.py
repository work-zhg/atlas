from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = [
    "ClosedTenant",
    "Outlet",
    "OutletStatus",
    "account_name",
    "alert_account_name",
    "database_name",
]


class OutletStatus(StrEnum):
    OPENING = "opening"
    OPEN = "open"
    CLOSING = "closing"


def database_name(tenant_uuid: UUID) -> str:
    return f"mart_{tenant_uuid.hex}"


def account_name(tenant_uuid: UUID) -> str:
    return f"rpt_{tenant_uuid.hex}"


def alert_account_name(tenant_uuid: UUID) -> str:
    return f"alt_{tenant_uuid.hex}"


class Outlet(TenantOwned, Timestamps, Base):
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


class ClosedTenant(Timestamps, Base):
    __tablename__ = "dp_closed_tenant"

    id: Mapped[int] = pk()
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    purge_cursor: Mapped[str] = mapped_column(Text, nullable=False, default="")
    purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    swept_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
