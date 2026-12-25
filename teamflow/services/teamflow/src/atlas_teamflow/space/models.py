from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Keys, Stamped

__all__ = ["FlowSpace", "SpaceStatus"]


class SpaceStatus(StrEnum):
    APPLYING = "applying"
    ACTIVE = "active"
    READONLY = "readonly"
    RELEASED = "released"

    @property
    def readable(self) -> bool:
        return self in (SpaceStatus.ACTIVE, SpaceStatus.READONLY)


class FlowSpace(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_flow_space"

    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    process_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=SpaceStatus.APPLYING, nullable=False)
    created_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    release_reason: Mapped[str | None] = mapped_column(String(16))

    __table_args__ = (
        CheckConstraint(
            "status IN ('applying','active','readonly','released')", name="status_enum"
        ),
    )

    def can_write(self) -> bool:
        return self.status == SpaceStatus.ACTIVE
