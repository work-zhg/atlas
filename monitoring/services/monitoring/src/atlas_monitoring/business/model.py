from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import SOURCE_LOCALE, utcnow, uuid7
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, Date, Float, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..configs import Level
from ..db.base import Base, Timestamps, pk
from ..notify.message_row import MessageColumns

__all__ = [
    "BizAlert",
    "BizChannel",
    "BizMessage",
    "Catalogue",
    "EndReason",
    "Notice",
    "NoticeKind",
    "Rule",
    "RuleState",
    "RuleVersion",
    "Source",
]


class RuleState(StrEnum):
    DRAFT = "draft"
    ON = "on"
    OFF = "off"


class EndReason(StrEnum):
    BACK = "back"
    NEW_PERIOD = "new_period"
    CHANGED = "changed"
    STOPPED = "stopped"


class NoticeKind(StrEnum):
    FIRED = "fired"
    LEVEL = "level"
    REMINDER = "reminder"
    RECOVERED = "recovered"


class Catalogue(Timestamps, Base):
    __tablename__ = "mon_biz_catalog"

    id: Mapped[int] = pk()
    provider: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)


class Source(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_source"

    id: Mapped[int] = pk()
    source_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database: Mapped[str] = mapped_column(Text, nullable=False)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    password_kms: Mapped[str] = mapped_column(Text, nullable=False)
    rules_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    seen_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    data_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_dates: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)
    evaluated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_try_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")


class Rule(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_rule"
    __table_args__ = (UniqueConstraint("tenant_uuid", "name", name="uk_mon_biz_rule_name"),)

    id: Mapped[int] = pk()
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, default=RuleState.DRAFT.value, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    draft_category: Mapped[str | None] = mapped_column(Text, nullable=True)
    live_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_uid: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    objects: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    trouble: Mapped[str | None] = mapped_column(Text, nullable=True)
    trouble_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("trouble", "trouble_text")

    @property
    def categories(self) -> set[str]:
        return {self.category, self.draft_category or self.category}


class RuleVersion(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_rule_version"
    __table_args__ = (UniqueConstraint("rule_uuid", "version", name="uk_mon_biz_rule_version"),)

    id: Mapped[int] = pk()
    version_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    changes = SpokenText("summary", "summary_text")
    author: Mapped[str] = mapped_column(Text, nullable=False)
    author_uid: Mapped[str] = mapped_column(Text, nullable=False)


class BizAlert(TenantOwned, Timestamps, Base):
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
    category: Mapped[str] = mapped_column(Text, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    object_name: Mapped[str] = mapped_column(Text, nullable=False)
    open_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    ended_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    about: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, nullable=False)
    data_date: Mapped[date] = mapped_column(Date, nullable=False)
    started_on: Mapped[date] = mapped_column(Date, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    end_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    silenced_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    silenced_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    silenced_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    told_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    told_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    reminders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tell_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def shown_value(self) -> float:
        return self.value if self.ended_value is None else self.ended_value

    def silenced(self, now: datetime) -> bool:
        if self.silenced_until is None or now >= self.silenced_until:
            return False
        return self.level != Level.CRITICAL or self.silenced_level == Level.CRITICAL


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


class BizChannel(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_channel"
    __table_args__ = (UniqueConstraint("tenant_uuid", "name", name="uk_mon_biz_channel_name"),)

    id: Mapped[int] = pk()
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    people: Mapped[list[dict[str, str]]] = mapped_column(JSONType, default=list, nullable=False)
    locale: Mapped[str] = mapped_column(
        Text, default=SOURCE_LOCALE, server_default=SOURCE_LOCALE, nullable=False
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("last_error", "last_error_text")


class BizMessage(TenantOwned, MessageColumns, Base):
    __tablename__ = "mon_biz_message"
    __table_args__ = (
        Index("ix_mon_biz_message_status_next", "status", "next_try_at"),
        Index("ix_mon_biz_message_tenant_created", "tenant_uuid", "created_at"),
    )

    rule_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    combined: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
