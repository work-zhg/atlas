from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..channels import ChatKind, Target
from ..db.base import Base, Timestamps, pk
from ..db.queue import Queued

__all__ = ["Chat", "Inbound", "InboundStatus"]


class InboundStatus(StrEnum):
    RECEIVED = "received"
    UNVERIFIED = "unverified"
    HANDED = "handed"
    IGNORED = "ignored"
    EXPIRED = "expired"


class Chat(TenantOwned, Timestamps, Base):
    __tablename__ = "msg_chat"
    __table_args__ = (
        Index("uk_msg_chat", "bot_uuid", "external_id", unique=True),
        CheckConstraint("kind IN ('single','group')", name="kind_enum"),
    )

    id: Mapped[int] = pk()
    chat_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[ChatKind] = mapped_column(String(16), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    peer_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_in_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def target(self) -> Target:
        return Target(self.kind, self.external_id, self.peer_id)


class Inbound(Queued, TenantOwned, Timestamps, Base):
    __tablename__ = "msg_inbound"
    __table_args__ = (
        Index("uk_msg_inbound", "bot_uuid", "external_id", unique=True),
        Index("ix_msg_inbound_time", "tenant_uuid", "created_at", "inbound_uuid"),
        Index("ix_msg_inbound_due", "status", "next_try_at"),
        Index("ix_msg_inbound_order", "order_key", "id"),
        Index("ix_msg_inbound_account", "account_uuid", "status"),
        CheckConstraint(
            "status IN ('received','unverified','handed','ignored','expired')", name="status_enum"
        ),
    )

    id: Mapped[int] = pk()
    inbound_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    account_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    conversation: Mapped[str] = mapped_column(String(200), nullable=False)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
