"""审计的表和它的取值。"""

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

#: crypto = 加解密；admin = 管理操作
type AuditCategory = Literal["crypto", "admin"]


class AuditAction(StrEnum):
    # 加解密
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
    REWRAP = "rewrap"
    DATA_KEY = "data_key"
    # 密钥
    KEY_CREATE = "key_create"
    KEY_UPDATE = "key_update"
    KEY_ROTATE = "key_rotate"
    KEY_STATUS = "key_status"
    # 版本
    VERSION_DISABLE = "version_disable"
    VERSION_ENABLE = "version_enable"
    SCHEDULE_DESTROY = "schedule_destroy"
    CANCEL_DESTROY = "cancel_destroy"
    DESTROY = "destroy"
    # 调用方
    GRANT = "grant"
    REVOKE = "revoke"
    # 根密钥
    ROOT_REWRAP = "root_rewrap"

    @property
    def category(self) -> AuditCategory:
        return "crypto" if self in _CRYPTO else "admin"


_CRYPTO = {AuditAction.ENCRYPT, AuditAction.DECRYPT, AuditAction.REWRAP, AuditAction.DATA_KEY}
#: 读了某个版本的（「最近一次解密」按它们算：换新也要先解开旧版本）
READS = (AuditAction.DECRYPT.value, AuditAction.REWRAP.value)


class Outcome(StrEnum):
    OK = "ok"
    DENIED = "denied"
    FAILED = "failed"


class AuditEvent(Base):
    """审计记录：只追加。"""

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
    #: 冗余一份，便于阅读（密钥不存在的被拒请求也照记它写的编码）
    key_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 请求里的 X-Caller-App（不在任何密钥上的也照记）
    caller_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 人：管理操作必有；加解密时请求里有 X-Uid 就记
    actor_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 人的名字（冗余一份，便于阅读，不用再问用户中心）
    actor_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 请求头 X-Tenant-Id，有就记
    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 管理操作的参数摘要；加解密不记（换新记一下换到哪个版本）
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    outcome: Mapped[str] = mapped_column(String(8))
    #: 被拒、失败的内部原因，例如 version_pending_destroy、not_granted
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 哪个副本处理的
    instance: Mapped[str | None] = mapped_column(String(64), nullable=True)


@dataclass(frozen=True)
class AuditFilter:
    key_uuid: UUID | None = None
    key_code: str | None = None
    caller: str | None = None
    actor_uid: UUID | None = None
    action: str | None = None
    #: crypto / admin
    category: str | None = None
    #: ok / denied / failed / bad（被拒或失败）
    outcome: str | None = None
    tenant_uuid: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
    #: 人名、请求号、租户（uuid 前缀）
    q: str | None = None
