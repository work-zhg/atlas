from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk

__all__ = ["Grant"]


class Grant(Base):
    __tablename__ = "kms_grant"
    __table_args__ = (
        UniqueConstraint("key_uuid", "caller_code", "operation", name="uk_grant"),
        Index("ix_grant_caller", "caller_code"),
    )

    id: Mapped[int] = pk()
    grant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    key_uuid: Mapped[UUID] = mapped_column(UUIDType)
    caller_code: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(16))
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
