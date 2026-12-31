from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UUIDType
from sqlalchemy import Date, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Alert", "AlertKind"]


class AlertKind(StrEnum):
    LATE = "late"
    BEHIND = "behind"
    STUCK = "stuck"
    FLUCTUATION = "fluctuation"
    SOURCE = "source"
    RECOUNT = "recount"


class Alert(Timestamps, Base):
    __tablename__ = "dp_alert"
    __table_args__ = (Index("ix_dp_alert_created", "created_at"),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    message_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    words = SpokenText("message", "message_text")
    biz_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    batch_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
