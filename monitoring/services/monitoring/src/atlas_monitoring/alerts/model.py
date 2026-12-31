from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_dataviews import Cell
from atlas_servicekit import JSONType, SpokenJSON, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, Date, Float, Index, Integer, Select, Text, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..rules.definition import Engine, Level

__all__ = ["STEADY", "Alert", "EndReason", "Notice", "NoticeKind", "current_alerts", "end_alerts"]

STEADY = timedelta(minutes=30)


class EndReason(StrEnum):
    BACK = "back"
    CHANGED = "changed"
    STOPPED = "stopped"


class NoticeKind(StrEnum):
    FIRED = "fired"
    LEVEL = "level"
    REMINDER = "reminder"
    RECOVERED = "recovered"


class _BeforeViews:
    category: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Alert(TenantOwned, Timestamps, _BeforeViews, Base):
    __tablename__ = "mon_biz_alert"
    __table_args__ = (
        Index("ix_mon_biz_alert_tenant_ended", "tenant_uuid", "ended_at"),
        Index("ix_mon_biz_alert_rule", "rule_uuid", "started_at"),
        Index("ix_mon_biz_alert_tell", "tell_at"),
    )

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    rule_name: Mapped[str] = mapped_column(Text, nullable=False)
    engine: Mapped[str] = mapped_column(
        Text, default=Engine.SQL.value, server_default=Engine.SQL.value, nullable=False
    )
    views: Mapped[str] = mapped_column(Text, default="", server_default="-", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    object_name: Mapped[str] = mapped_column(Text, nullable=False)
    open_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    hits: Mapped[list[int]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    row: Mapped[dict[str, Cell]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    ended_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    about: Mapped[dict[str, Any] | None] = mapped_column(SpokenJSON, nullable=True)
    trace: Mapped[list[list[float]]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    data_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    end_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    suppressed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    silenced_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    silenced_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    silenced_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_ids: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    told_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    told_hits: Mapped[list[int]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    told_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    reminders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tell_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def silenced(self, now: datetime) -> bool:
        if self.silenced_until is None or now >= self.silenced_until:
            return False
        return self.level != Level.CRITICAL or self.silenced_level == Level.CRITICAL

    @property
    def said(self) -> tuple[str, str]:
        about = self.about or {}
        return about.get("value") or "", about.get("condition") or ""


class Notice(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_notice"
    __table_args__ = (Index("ix_mon_biz_notice_alert", "alert_uuid", "id"),)

    id: Mapped[int] = pk()
    notice_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel_name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    message_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True, nullable=True)


def current_alerts(rule_uuid: UUID, now: datetime) -> Select[tuple[Alert]]:
    lately = or_(Alert.open_key.is_not(None), Alert.ended_at > now - STEADY)
    mine = select(Alert).where(Alert.rule_uuid == rule_uuid, lately)
    return mine.order_by(Alert.id).with_for_update()


async def end_alerts(s: AsyncSession, rule_uuid: UUID, why: EndReason, now: datetime) -> None:
    await s.execute(
        update(Alert)
        .where(Alert.rule_uuid == rule_uuid, Alert.open_key.is_not(None))
        .values(open_key=None, ended_at=now, end_reason=why.value, tell_at=None)
    )
