"""mon_channel 发到哪；mon_message 要发的和发过的；mon_delivery 一个对象的这一次通知过谁。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["BotFormat", "Channel", "ChannelKind", "Delivery", "MessageStatus", "Outgoing"]


class ChannelKind(StrEnum):
    BOT = "bot"
    MAIL = "mail"


class BotFormat(StrEnum):
    """哪一家的群机器人：地址在哪个域名下、消息长什么样都不同。"""

    FEISHU = "feishu"
    DINGTALK = "dingtalk"
    WECOM = "wecom"


class MessageStatus(StrEnum):
    #: 等着发，或者没发出去、过一会儿再试
    WAITING = "waiting"
    SENT = "sent"
    #: 几个收件地址里有的被退回
    PARTIAL = "partial"
    #: 试了很多次都没发出去，不再试
    FAILED = "failed"


class Channel(Timestamps, Base):
    __tablename__ = "mon_channel"

    id: Mapped[int] = pk()
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    #: 群机器人：哪一家、地址的 KMS 密文、给人看的几位尾数
    bot_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_hint: Mapped[str] = mapped_column(Text, default="", nullable=False)
    addresses: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    #: 运维群：部署时配好的，页面上不能改、不能删；地址在部署的机密里，不在库里
    fixed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 连着几次没发出去、最近一次为什么
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Outgoing(Timestamps, Base):
    __tablename__ = "mon_message"
    __table_args__ = (Index("ix_mon_message_status_next", "status", "next_try_at"),)

    id: Mapped[int] = pk()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 渠道删了以后，记录里还看得出发给了谁
    channel_name: Mapped[str] = mapped_column(Text, nullable=False)
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, index=True, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    #: 说的是恢复，不是触发
    recovery: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    #: 这一条里有几个对象
    objects: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, default=MessageStatus.WAITING.value, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Delivery(Timestamps, Base):
    __tablename__ = "mon_delivery"
    __table_args__ = (Index("uk_mon_delivery", "alert_uuid", "route_key", unique=True),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 渠道 + 级别（configs/definition.py 的 Route.key）
    route_key: Mapped[str] = mapped_column(Text, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    #: 最近一次存下要发的那一条是什么时候；隔多久再提醒从这里算
    last_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: 就是哪一条消息：发没发出去看它。消息过了保留期会清掉
    message_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
