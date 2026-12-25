from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk

type AuditCategory = Literal["crypto", "admin"]


class AuditAction(StrEnum):
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
    REWRAP = "rewrap"
    DATA_KEY = "data_key"
    KEY_CREATE = "key_create"
    KEY_UPDATE = "key_update"
    KEY_ROTATE = "key_rotate"
    KEY_STATUS = "key_status"
    VERSION_DISABLE = "version_disable"
    VERSION_ENABLE = "version_enable"
    SCHEDULE_DESTROY = "schedule_destroy"
    CANCEL_DESTROY = "cancel_destroy"
    DESTROY = "destroy"
    GRANT = "grant"
    REVOKE = "revoke"
    ROOT_REWRAP = "root_rewrap"

    @property
    def category(self) -> AuditCategory:
        return "crypto" if self in _CRYPTO else "admin"


_CRYPTO = {AuditAction.ENCRYPT, AuditAction.DECRYPT, AuditAction.REWRAP, AuditAction.DATA_KEY}
READS = (AuditAction.DECRYPT.value, AuditAction.REWRAP.value)


class Outcome(StrEnum):
    OK = "ok"
    DENIED = "denied"
    FAILED = "failed"


class AuditEvent(Base):
    __tablename__ = "kms_audit_event"
    __table_args__ = (
        Index("ix_audit_key_time", "key_uuid", "created_at"),
        Index("ix_audit_caller_time", "caller_code", "created_at"),
        Index("ix_audit_tenant_time", "tenant_uuid", "created_at"),
        Index("ix_audit_time", "created_at"),
    )

    id: Mapped[int] = pk()
    event_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    category: Mapped[AuditCategory] = mapped_column(String(8))
    action: Mapped[str] = mapped_column(String(24))
    key_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    key_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    caller_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    outcome: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instance: Mapped[str | None] = mapped_column(String(64), nullable=True)


@dataclass(frozen=True)
class AuditFilter:
    key_uuid: UUID | None = None
    key_code: str | None = None
    caller: str | None = None
    actor_uid: UUID | None = None
    action: str | None = None
    category: str | None = None
    outcome: str | None = None
    tenant_uuid: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
    q: str | None = None
