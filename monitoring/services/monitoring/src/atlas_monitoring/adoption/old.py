from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import SOURCE_LOCALE, utcnow, uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = [
    "OldCatalogue",
    "OldChannel",
    "OldConfig",
    "OldConfigVersion",
    "OldDelivery",
    "OldMessage",
    "OldMessenger",
    "OldMetric",
    "OldPlatformAlert",
    "OldRule",
    "OldRuleVersion",
    "OldSource",
]


class OldConfig(Timestamps, Base):
    __tablename__ = "mon_config"

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    state: Mapped[str] = mapped_column(Text, default="draft", nullable=False)
    live_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)
    adopted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OldConfigVersion(Timestamps, Base):
    __tablename__ = "mon_config_version"
    __table_args__ = (Index("uk_mon_config_version", "config_uuid", "version", unique=True),)

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    author: Mapped[str] = mapped_column(Text, nullable=False)


class OldPlatformAlert(Timestamps, Base):
    __tablename__ = "mon_alert"
    __table_args__ = (Index("ix_mon_alert_config_started", "config_uuid", "started_at"),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    config_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels: Mapped[dict[str, str]] = mapped_column(JSONType, nullable=False)
    values: Mapped[dict[str, float | None]] = mapped_column(JSONType, default=dict, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    name_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    open_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True, nullable=True)
    silenced_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    silenced_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    silence_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recovery_told: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class OldChannel(Timestamps, Base):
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
    system_alerts: Mapped[str] = mapped_column(Text, default="none", nullable=False)
    fixed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    adopted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OldMessage(Timestamps, Base):
    __tablename__ = "mon_message"
    __table_args__ = (Index("ix_mon_message_status_next", "status", "next_try_at"),)

    config_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True, nullable=True)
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
    objects: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, default="waiting", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    round: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)


class OldMessenger(Timestamps, Base):
    __tablename__ = "mon_messenger"

    id: Mapped[int] = pk()
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    channel: Mapped[str] = mapped_column(Text, unique=True, nullable=False)


class OldDelivery(Timestamps, Base):
    __tablename__ = "mon_delivery"
    __table_args__ = (Index("uk_mon_delivery", "alert_uuid", "route_key", unique=True),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    route_key: Mapped[str] = mapped_column(Text, nullable=False)
    channel_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    message_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)


class OldMetric(Timestamps, Base):
    __tablename__ = "mon_metric"

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    running_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    series: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows: Mapped[list[Any]] = mapped_column(JSONType, default=list, nullable=False)


class OldCatalogue(Timestamps, Base):
    __tablename__ = "mon_biz_catalog"

    id: Mapped[int] = pk()
    provider: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)


class OldSource(TenantOwned, Timestamps, Base):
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


class OldRule(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_rule"
    __table_args__ = (UniqueConstraint("tenant_uuid", "name", name="uk_mon_biz_rule_name"),)

    id: Mapped[int] = pk()
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, default="draft", nullable=False)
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
    adopted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OldRuleVersion(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_biz_rule_version"
    __table_args__ = (UniqueConstraint("rule_uuid", "version", name="uk_mon_biz_rule_version"),)

    id: Mapped[int] = pk()
    version_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    author_uid: Mapped[str] = mapped_column(Text, nullable=False)
