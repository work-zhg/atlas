from __future__ import annotations

from datetime import datetime
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import ArchiveStatus, Audited, Base, Keys, Stamped

__all__ = ["DigitalEmployee", "Team"]


class Team(TenantOwned, Keys, Audited, Base):
    __tablename__ = "tf_team"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[ArchiveStatus] = mapped_column(String(16), default="active", nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(UUIDType)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "name", name="uq_tf_team_name"),
        CheckConstraint("status IN ('active','archived')", name="status_enum"),
    )


class DigitalEmployee(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_team_agent"

    team_uuid: Mapped[UUID] = mapped_column(ForeignKey("tf_team.uuid"), nullable=False)
    atlas_agent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_uid: Mapped[UUID | None] = mapped_column(UUIDType)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str | None] = mapped_column(String(16))
    model: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    added_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (UniqueConstraint("team_uuid", "atlas_agent_id", name="uq_tf_team_agent"),)
