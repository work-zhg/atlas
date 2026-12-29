from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Alert", "AlertKind"]


class AlertKind(StrEnum):
    BASE = "base"
    BUSINESS = "business"


class Alert(Timestamps, Base):
    __tablename__ = "mon_alert"
    __table_args__ = (Index("ix_mon_alert_config_started", "config_uuid", "started_at"),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    config_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels: Mapped[dict[str, str]] = mapped_column(JSONType, nullable=False)
    values: Mapped[dict[str, float | None]] = mapped_column(JSONType, default=dict, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    name_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    title = SpokenText("name", "name_text")
    said = SpokenText("summary", "summary_text")
    open_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True, nullable=True)
    silenced_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    silenced_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recovery_told: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def silenced(self, now: datetime) -> bool:
        return self.silenced_until is not None and now < self.silenced_until
