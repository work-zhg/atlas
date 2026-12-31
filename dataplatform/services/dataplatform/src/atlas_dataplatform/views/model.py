from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["ClosedTenant", "RegistrationState", "ViewRegistration"]


class RegistrationState(StrEnum):
    WAITING = "waiting"
    DONE = "done"


class ViewRegistration(TenantOwned, Timestamps, Base):
    __tablename__ = "dp_view_registration"
    __table_args__ = (
        Index("uk_dp_view_registration", "tenant_uuid", "view_name", unique=True),
        Index("ix_dp_view_registration_waiting", "state", "next_try_at"),
    )

    id: Mapped[int] = pk()
    registration_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    view_name: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ClosedTenant(Timestamps, Base):
    __tablename__ = "dp_closed_tenant"

    id: Mapped[int] = pk()
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    purge_cursor: Mapped[str] = mapped_column(Text, nullable=False, default="")
    purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    swept_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
