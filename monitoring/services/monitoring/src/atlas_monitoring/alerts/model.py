"""mon_alert：一个对象超了一次，从开始到恢复是一行。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Alert", "AlertKind"]


class AlertKind(StrEnum):
    #: 平台自己坏没坏：Alertmanager 直接发，这里只抄一份
    BASE = "base"
    #: 页面上配的：由本服务发
    BUSINESS = "business"


class Alert(Timestamps, Base):
    __tablename__ = "mon_alert"
    __table_args__ = (Index("ix_mon_alert_config_started", "config_uuid", "started_at"),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: 业务告警：哪条配置的哪条规则；基础告警没有
    config_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 对象：业务告警是维度的列名 → 取值，基础告警是 Alertmanager 给的全部标签
    labels: Mapped[dict[str, str]] = mapped_column(JSONType, nullable=False)
    #: 最近看到的数（值的列名 → 数）
    values: Mapped[dict[str, float | None]] = mapped_column(JSONType, default=dict, nullable=False)
    #: 基础告警自带的说明
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    #: 没恢复时是这个对象的标识，恢复了清空：唯一约束保证同一个对象同时只有一行没恢复的
    open_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    #: Alertmanager 说恢复了，但还没核对过；又响了就清空
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True, nullable=True)
    #: 静默到什么时候、谁、为什么
    silenced_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    silenced_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 基础告警的静默在 Alertmanager 上，这是它的编号
    silence_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 恢复以后，该通知恢复的通知过了没有
    recovery_told: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def silenced(self, now: datetime) -> bool:
        return self.silenced_until is not None and now < self.silenced_until
