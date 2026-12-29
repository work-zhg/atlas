from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

VISIBILITIES = ("public", "private")
EGRESS = ("direct", "proxy")
KEY_TYPES = ("user", "client")
KEY_STATUSES = ("pending", "active", "blocked")


type Visibility = Literal["public", "private"]
type KeyType = Literal["user", "client"]
type KeyStatus = Literal["pending", "active", "blocked"]
type MarketStatus = Literal["listed", "delisted", "disabled"]
type AdoptionSource = Literal["OPEN_DEFAULT", "TENANT", "OPS_OFFER", "MIGRATED"]
type CallStatus = Literal["ok", "error", "interrupted"]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class GwModel(TenantOwned, _Row, Base):
    __tablename__ = "gw_model"

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    caps: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    visibility: Mapped[Visibility] = mapped_column(String(16), default="private", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        UniqueConstraint("tenant_uuid", "name", name="uq_gw_model_tenant_uuid_name"),
    )


class GwAccount(TenantOwned, _Row, Base):
    __tablename__ = "gw_account"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoints: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_cipher: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    egress: Mapped[str] = mapped_column(String(16), default="direct", nullable=False)
    first_content_timeout_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    balance_alert: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    remark: Mapped[str] = mapped_column(Text, default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    balance: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    balance_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    check_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    check_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    check_problem = SpokenText("check_error", "check_error_text", most=1000)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("egress IN ('direct','proxy')", name="egress"),
        UniqueConstraint("tenant_uuid", "name", name="uq_gw_account_tenant_uuid_name"),
    )


class GwRoute(TenantOwned, _Row, Base):
    __tablename__ = "gw_route"

    model_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    upstream_model: Mapped[str] = mapped_column(String(200), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    param_style: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)

    __table_args__ = (
        CheckConstraint("weight > 0", name="weight"),
        UniqueConstraint("model_uuid", "account_uuid", "upstream_model", name="uq_gw_route_target"),
    )


class GwApiKey(TenantOwned, _Row, Base):
    __tablename__ = "gw_api_key"

    key_type: Mapped[KeyType] = mapped_column(String(16), nullable=False)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    client_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    name_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    title = SpokenText("name", "name_text", most=200)

    label: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    models: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    effective_models: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    status: Mapped[KeyStatus] = mapped_column(String(16), nullable=False)
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    prev_digest: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    prev_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cap_monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    cap_rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cap_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    block_reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    block_reason_text: Mapped[dict[str, Any] | None] = mapped_column(
        JSONTypeNullable, nullable=True
    )
    blocked_for = SpokenText("block_reason", "block_reason_text", most=200)

    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        CheckConstraint("key_type IN ('user','client')", name="key_type"),
        CheckConstraint("status IN ('pending','active','blocked')", name="status"),
        CheckConstraint(
            "(key_type = 'user' AND user_uuid IS NOT NULL AND client_type IS NULL) OR "
            "(key_type = 'client' AND user_uuid IS NULL AND client_type IS NOT NULL "
            "AND client_code IS NOT NULL)",
            name="owner",
        ),
        Index("ix_gw_api_key_user", "user_uuid", postgresql_where=text("key_type = 'user'")),
        Index(
            "uq_gw_api_key_client",
            "tenant_uuid",
            "client_type",
            "client_code",
            unique=True,
            postgresql_where=text("key_type = 'client'"),
        ),
        Index(
            "uq_gw_api_key_digest",
            "secret_digest",
            unique=True,
            postgresql_where=text("secret_digest IS NOT NULL"),
        ),
    )


MARKET_STATUSES = ("listed", "delisted", "disabled")
ADOPTION_SOURCES = ("OPEN_DEFAULT", "TENANT", "OPS_OFFER", "MIGRATED")


class GwMarketModel(_Row, Base):
    __tablename__ = "gw_market_model"

    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    caps: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[MarketStatus] = mapped_column(String(16), default="listed", nullable=False)
    delist_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    default_adopt: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concurrency: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoints: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)
    upstream_model: Mapped[str] = mapped_column(String(200), nullable=False)
    param_style: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    egress: Mapped[str] = mapped_column(String(16), default="direct", nullable=False)
    first_content_timeout_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    check_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    check_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    check_problem = SpokenText("check_error", "check_error_text", most=1000)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    @property
    def adoptable(self) -> bool:
        return self.status == "listed"

    def mark(self, status: MarketStatus, reason: str = "") -> None:
        self.status = status
        self.delist_reason = (reason.strip()[:200] or None) if status == "delisted" else None

    __table_args__ = (
        CheckConstraint("status IN ('listed','delisted','disabled')", name="status"),
        CheckConstraint("egress IN ('direct','proxy')", name="egress"),
    )


class GwMarketAdoption(TenantOwned, _Row, Base):
    __tablename__ = "gw_market_adoption"

    market_model_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    visibility: Mapped[Visibility] = mapped_column(String(16), default="public", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[AdoptionSource] = mapped_column(String(16), default="TENANT", nullable=False)
    rpm_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concurrency_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        CheckConstraint(
            "source IN ('OPEN_DEFAULT','TENANT','OPS_OFFER','MIGRATED')", name="source"
        ),
        UniqueConstraint(
            "tenant_uuid", "market_model_uuid", name="uq_gw_market_adoption_tenant_model"
        ),
    )


class GwParamStyle(_Row, Base):
    __tablename__ = "gw_param_style"

    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    base: Mapped[str | None] = mapped_column(String(64), nullable=True)
    templates: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class GwAudit(TenantOwned, _Row, Base):
    __tablename__ = "gw_audit"

    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    __table_args__ = (Index("ix_gw_audit_target_at", "target", "created_at"),)


class GwModelCall(TenantOwned, Base):
    __tablename__ = "gw_model_call"

    id: Mapped[int] = mapped_column(BigInteger, autoincrement=True, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    call_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    key_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    key_kind: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    session_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    entry_format: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[CallStatus] = mapped_column(String(16), nullable=False)
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    attempts: Mapped[list[dict[str, Any]]] = mapped_column(SpokenJSON, default=list, nullable=False)
    first_content_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cache_hit_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    estimated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=0, nullable=False)
    notes: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, default=dict, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("id", "started_at", name="pk_gw_model_call"),
        Index("uq_gw_model_call_uuid", "call_uuid", "started_at", unique=True),
        Index("ix_gw_model_call_tenant_time", "tenant_uuid", "started_at"),
        Index("ix_gw_model_call_key_time", "tenant_uuid", "key_uuid", "started_at"),
        Index("ix_gw_model_call_model_time", "tenant_uuid", "model", "started_at"),
        {"postgresql_partition_by": "RANGE (started_at)"},
    )
