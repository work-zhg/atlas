from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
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

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

TOPIC_STATUSES = ("active", "split", "deleted")
ENTRY_STATUSES = ("active", "deleted")
REVISION_KINDS = ("write", "undo", "restore", "move", "split")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class Scope(_Row, Base):
    __tablename__ = "mem_scope"

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    key_fields: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    check_permission: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class MemoryInstance(TenantOwned, _Row, Base):
    __tablename__ = "mem_instance"

    scope_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    key: Mapped[dict[str, str]] = mapped_column(JSONType, nullable=False)
    key_text: Mapped[str] = mapped_column(String(512), nullable=False)
    version_seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    entry_seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    uc_registered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    owner_uid: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "scope_uuid", "key_text"),
        Index("ix_mem_instance_key", "key", postgresql_using="gin"),
    )

    def next_version(self) -> int:
        self.version_seq += 1
        return self.version_seq

    def next_number(self) -> int:
        self.entry_seq += 1
        return self.entry_seq

    def mark_registered(self, owner_uid: str | None) -> None:
        self.uc_registered = True
        if owner_uid is not None:
            self.owner_uid = owner_uid


class Topic(TenantOwned, _Row, Base):
    __tablename__ = "mem_topic"

    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attrs: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    entry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    split_into: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('active','split','deleted')", name="status"),
        Index(
            "ux_mem_topic_code",
            "instance_uuid",
            "code",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    def revise(self, description: str | None, attrs: dict[str, Any] | None) -> None:
        if description is not None:
            self.description = description.strip()
        if attrs is not None:
            self.attrs = attrs

    def mark_split(self, codes: list[str], version: int) -> None:
        self.status = "split"
        self.split_into = codes
        self.version = version
        self.entry_count = self.char_count = 0

    def retire(self) -> None:
        self.status = "deleted"


class Entry(TenantOwned, _Row, Base):
    __tablename__ = "mem_entry"

    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    topic_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    origin: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_rev_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    retired_rev_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    superseded_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('active','deleted')", name="status"),
        UniqueConstraint("instance_uuid", "number"),
        Index("ix_mem_entry_topic", "topic_uuid", "status"),
    )

    def retire(self, rev_uuid: UUID, at: datetime, successor: int | None) -> None:
        self.status = "deleted"
        self.retired_rev_uuid = rev_uuid
        self.retired_at = at
        self.superseded_by = successor

    def revive(self, topic: Topic) -> None:
        self.move_to(topic)
        self.status = "active"
        self.retired_rev_uuid = None
        self.retired_at = None
        self.superseded_by = None

    def move_to(self, topic: Topic) -> None:
        self.topic_uuid = topic.uuid


class Revision(TenantOwned, _Row, Base):
    __tablename__ = "mem_revision"

    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    topic_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    removed: Mapped[list[int]] = mapped_column(JSONType, default=list, nullable=False)
    added: Mapped[list[int]] = mapped_column(JSONType, default=list, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    origin: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    undoes_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    undone_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        CheckConstraint("kind IN ('write','undo','restore','move','split')", name="kind"),
        Index("ix_mem_revision_instance", "instance_uuid", "id"),
        Index(
            "ux_mem_revision_idem",
            "instance_uuid",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    def mark_undone(self, by: UUID) -> None:
        self.undone_by_uuid = by

    def scrub(self, gone: set[int]) -> bool:
        removed = [n for n in self.removed or [] if n not in gone]
        added = [n for n in self.added or [] if n not in gone]
        if self.kind in ("write", "undo", "restore") and not removed and not added:
            return True
        self.removed, self.added, self.result = removed, added, None
        self.detail = _strip_detail(self.detail, gone)
        return False


def _strip_detail(detail: dict[str, Any] | None, gone: set[int]) -> dict[str, Any] | None:
    if not detail:
        return detail
    out = dict(detail)
    if isinstance(out.get("entries"), list):
        out["entries"] = [n for n in out["entries"] if n not in gone]
    if isinstance(out.get("groups"), list):
        out["groups"] = [
            {**g, "entries": [n for n in g.get("entries", []) if n not in gone]}
            for g in out["groups"]
        ]
    return out
