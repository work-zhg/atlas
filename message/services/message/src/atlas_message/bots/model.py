from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Bot", "BotStatus"]


class BotStatus(StrEnum):
    READY = "ready"
    INVALID = "invalid"
    DISABLED = "disabled"


class Bot(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_bot"
    __table_args__ = (
        Index("uk_msg_bot_external", "channel", "external_id", unique=True),
        Index("ix_msg_bot_owner", "tenant_uuid", "owner_system"),
        CheckConstraint("status IN ('ready','invalid','disabled')", name="status_enum"),
    )

    id: Mapped[int] = pk()
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    owner_system: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[BotStatus] = mapped_column(
        String(16), nullable=False, default=BotStatus.READY.value
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("reason", "reason_text")
    credential_kms: Mapped[str] = mapped_column(Text, nullable=False)
    last_in_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    options: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)

    @property
    def usable(self) -> bool:
        return self.status == BotStatus.READY
