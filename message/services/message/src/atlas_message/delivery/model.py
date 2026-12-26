from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..db.queue import Queued

__all__ = ["Delivery", "DeliveryKind", "DeliveryStatus"]

type DeliveryKind = Literal["message", "bot_state"]


class DeliveryStatus(StrEnum):
    WAITING = "waiting"
    DELIVERED = "delivered"
    FAILED = "failed"


class Delivery(Queued, TenantOwned, Timestamps, Base):
    __tablename__ = "msg_delivery"
    __table_args__ = (
        Index("ix_msg_delivery_due", "status", "next_try_at"),
        Index("ix_msg_delivery_order", "order_key", "id"),
        Index("ix_msg_delivery_inbound", "inbound_uuid"),
        CheckConstraint("status IN ('waiting','delivered','failed')", name="status_enum"),
        CheckConstraint("kind IN ('message','bot_state')", name="kind_enum"),
    )

    id: Mapped[int] = pk()
    delivery_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    system: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[DeliveryKind] = mapped_column(String(16), nullable=False)
    inbound_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    chat_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    uid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    body: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    told_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
