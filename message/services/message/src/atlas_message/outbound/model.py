from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..db.queue import Queued

__all__ = ["Live", "LiveStatus", "Match", "Miss", "Outbound", "Recipient", "Send", "SendStatus"]


class SendStatus(StrEnum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"


class LiveStatus(StrEnum):
    NEW = "new"
    OPEN = "open"
    CLOSED = "closed"
    FAILED = "failed"


class Miss(StrEnum):
    GONE = "gone"
    NO_PHONE = "no_phone"
    NOT_FOUND = "not_found"
    REFUSED = "refused"


class Outbound(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_outbound"
    __table_args__ = (
        Index("uk_msg_outbound_client", "tenant_uuid", "system", "client_id", unique=True),
        Index("ix_msg_outbound_time", "tenant_uuid", "created_at", "message_uuid"),
    )

    id: Mapped[int] = pk()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    system: Mapped[str] = mapped_column(String(64), nullable=False)
    client_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    live_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)


class Send(Queued, TenantOwned, Timestamps, Base):
    __tablename__ = "msg_send"
    __table_args__ = (
        Index("ix_msg_send_due", "status", "next_try_at"),
        Index("ix_msg_send_order", "order_key", "id"),
        Index("ix_msg_send_message", "message_uuid"),
        Index("ix_msg_send_bot", "bot_uuid", "id"),
        CheckConstraint(
            "status IN ('queued','sending','sent','failed','unknown')", name="status_enum"
        ),
    )

    id: Mapped[int] = pk()
    send_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    batch: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    button: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Live(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_live"
    __table_args__ = (
        Index("uk_msg_live_client", "tenant_uuid", "system", "client_id", unique=True),
        CheckConstraint("status IN ('new','open','closed','failed')", name="status_enum"),
    )

    id: Mapped[int] = pk()
    live_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    system: Mapped[str] = mapped_column(String(64), nullable=False)
    client_id: Mapped[str] = mapped_column(String(200), nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")


class Recipient(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_recipient"
    __table_args__ = (Index("uk_msg_recipient", "message_uuid", "uid", unique=True),)

    id: Mapped[int] = pk()
    recipient_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    uid: Mapped[str] = mapped_column(String(64), nullable=False)
    batch: Mapped[int] = mapped_column(Integer, nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")


class Match(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_match"
    __table_args__ = (
        Index("uk_msg_match", "bot_uuid", "uid", unique=True),
        CheckConstraint("miss IN ('gone','no_phone','not_found','refused')", name="miss_enum"),
    )

    id: Mapped[int] = pk()
    match_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    uid: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    miss: Mapped[Miss | None] = mapped_column(String(16), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")
