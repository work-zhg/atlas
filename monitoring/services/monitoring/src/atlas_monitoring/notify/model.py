from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import SOURCE_LOCALE, uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..i18n import t

__all__ = [
    "OPS_CHANNEL",
    "BotFormat",
    "Channel",
    "ChannelKind",
    "Delivery",
    "MessageStatus",
    "Messenger",
    "Outgoing",
    "SystemAlerts",
    "channel_title",
]


class ChannelKind(StrEnum):
    BOT = "bot"
    MAIL = "mail"
    PERSON = "person"


class SystemAlerts(StrEnum):
    NONE = "none"
    CRITICAL = "critical"
    ALL = "all"


class BotFormat(StrEnum):
    """哪一家的群机器人：地址在哪个域名下、消息长什么样都不同。"""

    FEISHU = "feishu"
    DINGTALK = "dingtalk"
    WECOM = "wecom"


class MessageStatus(StrEnum):
    WAITING = "waiting"
    SENT = "sent"
    PARTIAL = "partial"
    FAILED = "failed"


OPS_CHANNEL = "运维群"


def channel_title(name: str) -> str:
    return t("channel.ops") if name == OPS_CHANNEL else name


class Channel(Timestamps, Base):
    __tablename__ = "mon_channel"

    id: Mapped[int] = pk()
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    bot_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_hint: Mapped[str] = mapped_column(Text, default="", nullable=False)
    locale: Mapped[str] = mapped_column(
        Text, default=SOURCE_LOCALE, server_default=SOURCE_LOCALE, nullable=False
    )
    addresses: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    bot_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    platform: Mapped[str | None] = mapped_column(Text, nullable=True)
    people: Mapped[list[dict[str, str]]] = mapped_column(JSONType, default=list, nullable=False)
    system_alerts: Mapped[str] = mapped_column(
        Text, default=SystemAlerts.NONE.value, nullable=False
    )
    fixed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("last_error", "last_error_text")


class Outgoing(Timestamps, Base):
    __tablename__ = "mon_message"
    __table_args__ = (Index("ix_mon_message_status_next", "status", "next_try_at"),)

    id: Mapped[int] = pk()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel_name: Mapped[str] = mapped_column(Text, nullable=False)
    config_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True, nullable=True)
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


class Messenger(Timestamps, Base):
    __tablename__ = "mon_messenger"

    id: Mapped[int] = pk()
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    channel: Mapped[str] = mapped_column(Text, unique=True, nullable=False)


class Delivery(Timestamps, Base):
    __tablename__ = "mon_delivery"
    __table_args__ = (Index("uk_mon_delivery", "alert_uuid", "route_key", unique=True),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    route_key: Mapped[str] = mapped_column(Text, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    message_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
