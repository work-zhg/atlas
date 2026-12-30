from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Timestamps, pk

__all__ = ["MessageColumns", "MessageStatus"]


class MessageStatus(StrEnum):
    WAITING = "waiting"
    SENT = "sent"
    PARTIAL = "partial"
    FAILED = "failed"


class MessageColumns(Timestamps):
    id: Mapped[int] = pk()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel_name: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    recovery: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    title_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    body_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    heading = SpokenText("title", "title_text")
    words = SpokenText("body", "body_text", most=100_000)
    objects: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, default=MessageStatus.WAITING.value, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    round: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")
