from __future__ import annotations

from datetime import datetime
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Contact"]


class Contact(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_account"
    __table_args__ = (
        Index(
            "uk_msg_account_external",
            "tenant_uuid",
            "channel",
            "org_id",
            "external_id",
            unique=True,
        ),
        Index("uk_msg_account_uid", "tenant_uuid", "channel", "uid", unique=True),
    )

    id: Mapped[int] = pk()
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    org_id: Mapped[str] = mapped_column(String(200), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    uid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
