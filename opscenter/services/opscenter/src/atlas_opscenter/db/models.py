from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "AuditEntry",
    "Base",
    "OperationStep",
    "SignupCounter",
    "SignupRecord",
    "SignupSettingsRow",
    "TenantOperation",
]

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _id() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


class AuditEntry(Base):
    __tablename__ = "ops_audit"

    id: Mapped[int] = _id()
    audit_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    operator_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    operator_name: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    module: Mapped[str | None] = mapped_column(String(32))
    target: Mapped[str | None] = mapped_column(String(200))
    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    result: Mapped[str | None] = mapped_column(String(16))
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        Index("ix_ops_audit_at", text("at DESC")),
        Index("ix_ops_audit_tenant", "tenant_uuid", text("at DESC")),
        Index("ix_ops_audit_module", "module", text("at DESC")),
    )


type OperationKind = Literal["OPEN", "SUSPEND", "RESUME", "CLOSE", "BACKFILL", "SETUP"]
type OperationStatus = Literal["RUNNING", "DONE", "VOID"]


class Initiator(StrEnum):
    """谁发起的操作。"""

    OPERATOR = "OPERATOR"
    SIGNUP = "SIGNUP"


class TenantOperation(Base):
    __tablename__ = "ops_tenant_operation"

    id: Mapped[int] = _id()
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    tenant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[OperationKind] = mapped_column(String(16), nullable=False)
    status: Mapped[OperationStatus] = mapped_column(String(16), default="RUNNING", nullable=False)
    initiator: Mapped[str] = mapped_column(
        String(16), default="OPERATOR", server_default="OPERATOR", nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(200))
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    requested_by: Mapped[UUID | None] = mapped_column(UUIDType)
    requested_by_name: Mapped[str | None] = mapped_column(String(32))
    audit_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    def finish(self) -> None:
        self._end("DONE")

    def void(self) -> None:
        self._end("VOID")

    def _end(self, status: OperationStatus) -> None:
        self.status, self.finished_at = status, utcnow()
        self.lease_owner = self.lease_until = None

    __table_args__ = (
        CheckConstraint(
            "kind IN ('OPEN','SUSPEND','RESUME','CLOSE','BACKFILL','SETUP')", name="kind_enum"
        ),
        CheckConstraint("status IN ('RUNNING','DONE','VOID')", name="status_enum"),
        CheckConstraint("initiator IN ('OPERATOR','SIGNUP')", name="initiator_enum"),
        Index(
            "uq_ops_tenant_operation_running",
            "tenant_uuid",
            unique=True,
            postgresql_where=text("status = 'RUNNING'"),
        ),
    )


class StepStatus(StrEnum):
    """FAILED 不是终态：到了 next_attempt_at 会再做。"""

    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class StepAction(StrEnum):
    """一步要对系统做的事，和运营接口契约一一对应。"""

    CREATE_TENANT = "CREATE_TENANT"
    CONFIRM_TENANT = "CONFIRM_TENANT"
    BLOCK = "BLOCK"
    UNBLOCK = "UNBLOCK"
    DELETE_TENANT = "DELETE_TENANT"
    CREATE = "CREATE"
    DELETE = "DELETE"
    SET_QUOTA = "SET_QUOTA"
    INSTALL_SKILLS = "INSTALL_SKILLS"
    SUSPEND = "SUSPEND"
    RESUME = "RESUME"
    PURGE = "PURGE"


class OperationStep(Base):
    __tablename__ = "ops_operation_step"

    id: Mapped[int] = _id()
    step_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    system: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.PENDING, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(SpokenJSON)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        CheckConstraint("status IN ('PENDING','DONE','FAILED')", name="status_enum"),
        Index("ix_ops_operation_step_due", "status", "next_attempt_at"),
    )

    problem = SpokenText("last_error", "last_error_text")


class SignupSettingsRow(Base):
    __tablename__ = "ops_signup_settings"

    id: Mapped[int] = _id()
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    plan: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    limits: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    reserved_codes: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    terms_url: Mapped[str | None] = mapped_column(String(512))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[UUID | None] = mapped_column(UUIDType)
    updated_by_name: Mapped[str | None] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class SignupRecord(Base):
    __tablename__ = "ops_signup_record"

    id: Mapped[int] = _id()
    signup_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    tenant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(64), nullable=False)
    admin_account: Mapped[str] = mapped_column(String(32), nullable=False)
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    receipt_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_ops_signup_record_created", "created_at"),
        Index("ix_ops_signup_record_ip", "ip", "created_at"),
    )


class SignupCounter(Base):
    __tablename__ = "ops_signup_counter"

    id: Mapped[int] = _id()
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("ip", "kind", "window_start", name="uk_ops_signup_counter_window"),
    )
