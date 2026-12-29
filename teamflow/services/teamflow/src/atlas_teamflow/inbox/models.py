from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import BigInteger, Boolean, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Keys, Stamped

__all__ = ["CHANNELS", "ChannelBinding", "Notification", "NotifyCursor", "TeamChannel"]

CHANNELS = ("wecom", "dingtalk", "email")


class Notification(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_notification"

    uid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    process_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    text_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    said = SpokenText("text", "text_text", most=300)
    link: Mapped[str] = mapped_column(String(300), nullable=False)
    event_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("process_uuid", "uid", name="uq_tf_notification_process"),)


class TeamChannel(TenantOwned, Keys, Base):
    __tablename__ = "tf_team_channel"

    team_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    wecom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dingtalk: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_digest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ChannelBinding(TenantOwned, Keys, Base):
    __tablename__ = "tf_channel_binding"

    uid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    account: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (UniqueConstraint("uid", "channel", name="uq_tf_channel_binding"),)


class NotifyCursor(Base):
    __tablename__ = "tf_notify_cursor"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    last_event_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
