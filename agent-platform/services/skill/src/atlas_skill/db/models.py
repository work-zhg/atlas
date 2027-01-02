from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import JSONType, SpokenJSON, UTCDateTime, UUIDType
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
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from ..check.scanner import ParsedSkill
from ..errors import Conflict, Invalid
from ..i18n import t
from ..versions.status import CheckState, DraftOrigin, VersionStatus

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

SKILL_STATUSES = tuple(s.value for s in VersionStatus)
RUNTIME_VISIBLE = tuple(s.value for s in VersionStatus.runtime_visible())
SKILL_SOURCES = ("builtin", "tenant", "imported", "market")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class Skill(TenantOwned, _Row, Base):
    __tablename__ = "skill"

    slug: Mapped[str] = mapped_column(String(63), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    origin_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "slug"),
        CheckConstraint("source IN ('builtin','tenant','imported','market')", name="source_enum"),
    )


class SkillVersion(TenantOwned, _Row, Base):
    __tablename__ = "skill_version"

    skill_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    skill: Mapped[Skill] = relationship(
        Skill,
        primaryjoin="foreign(SkillVersion.skill_uuid) == Skill.uuid",
        lazy="joined",
        innerjoin=True,
    )
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)

    description: Mapped[str] = mapped_column(Text, nullable=False)
    frontmatter: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    has_scripts: Mapped[bool] = mapped_column(Boolean, nullable=False)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    scan_result: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, nullable=False)

    origin: Mapped[str] = mapped_column(
        String(16), default=DraftOrigin.UPLOAD.value, nullable=False
    )
    base_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    check_state: Mapped[str] = mapped_column(
        String(16), default=CheckState.DONE.value, nullable=False
    )
    check_claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    submit_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    uploaded_by: Mapped[str] = mapped_column(String(255), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("skill_uuid", "version"),
        Index(
            "uq_skill_version_draft",
            "skill_uuid",
            unique=True,
            postgresql_where=text("status IN ('draft','pending_review')"),
        ),
        Index(None, "skill_uuid", "status"),
        CheckConstraint(
            "status IN ('draft','pending_review','rejected','published','disabled','revoked')",
            name="status_enum",
        ),
        CheckConstraint(
            "version IS NOT NULL OR status IN ('draft','pending_review','rejected')",
            name="released_has_version",
        ),
    )

    @property
    def slug(self) -> str:
        return self.skill.slug

    @property
    def runtime_visible(self) -> bool:
        return self.status in RUNTIME_VISIBLE

    @property
    def editing(self) -> bool:
        return self.status == VersionStatus.DRAFT

    def replace_content(self, parsed: ParsedSkill, *, origin: DraftOrigin) -> None:
        self.description, self.frontmatter = parsed.description, parsed.frontmatter
        self.content_hash, self.size_bytes = parsed.content_hash, parsed.size_bytes
        self.files, self.file_count = parsed.files, len(parsed.files)
        self.has_scripts, self.origin = parsed.has_scripts, origin.value
        self.await_check()

    def await_check(self) -> None:
        self.check_state, self.check_claimed_at = CheckState.PENDING.value, None

    def forget_review(self) -> None:
        self.reviewed_by = self.reviewed_at = self.review_note = None
        self.submit_reason = self.submitted_at = None

    def submit(self, reason: str) -> None:
        self.status, self.submit_reason = VersionStatus.PENDING_REVIEW.value, reason
        self.submitted_at, self.review_note = utcnow(), None

    def withdraw(self) -> None:
        self.status = VersionStatus.DRAFT.value

    def decided(self, reviewer: str, note: str | None) -> None:
        self.status = VersionStatus.DRAFT.value
        self.reviewed_by, self.reviewed_at, self.review_note = reviewer, utcnow(), note

    def publish_as(self, version: int, storage_key: str, *, actor: str) -> None:
        self.version, self.status, self.storage_key = version, VersionStatus.PUBLISHED, storage_key
        self.published_by, self.published_at = actor, utcnow()
        self.check_claimed_at = None

    def change_status(self, action: str, reason: str | None) -> None:
        transitions = {
            "disable": ((VersionStatus.PUBLISHED,), VersionStatus.DISABLED),
            "enable": ((VersionStatus.DISABLED,), VersionStatus.PUBLISHED),
            "revoke": ((VersionStatus.PUBLISHED, VersionStatus.DISABLED), VersionStatus.REVOKED),
        }
        if action not in transitions:
            raise Invalid(t("version.unknownAction", action=repr(action)))
        allowed, target = transitions[action]
        if action == "revoke" and not reason:
            raise Invalid(t("version.revokeNeedsReason"))
        if self.status not in allowed:
            raise Conflict(
                t(
                    "version.wrongStatus",
                    slug=self.slug,
                    version=self.version,
                    status=self.status,
                    action=action,
                )
            )
        self.status, self.status_reason = target, reason


class SkillCheckResult(TenantOwned, _Row, Base):
    __tablename__ = "skill_check_result"

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(80), nullable=False)
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    model_state: Mapped[str] = mapped_column(String(16), nullable=False)
    model_findings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    model_problem: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, default=dict, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "kind", "fingerprint"),
        CheckConstraint(
            "model_state IN ('none','done','too_large','unavailable')", name="model_state"
        ),
    )


class SkillApproval(TenantOwned, _Row, Base):
    __tablename__ = "skill_approval"

    skill_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    item: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(80), nullable=False)
    unchecked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    path: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    approved_by: Mapped[str] = mapped_column(String(255), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "skill_uuid",
            "item",
            "kind",
            "fingerprint",
            "unchecked",
            name="uq_skill_approval_grant",
        ),
    )


class MarketSkill(_Row, Base):
    __tablename__ = "market_skill"

    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)


class MarketSkillVersion(_Row, Base):
    __tablename__ = "market_skill_version"

    market_skill_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    skill: Mapped[MarketSkill] = relationship(
        MarketSkill,
        primaryjoin="foreign(MarketSkillVersion.market_skill_uuid) == MarketSkill.uuid",
        lazy="joined",
        innerjoin=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    frontmatter: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    has_scripts: Mapped[bool] = mapped_column(Boolean, nullable=False)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    scan_result: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, nullable=False)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_by: Mapped[str] = mapped_column(String(255), nullable=False)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("market_skill_uuid", "version"),
        CheckConstraint("status IN ('published','revoked')", name="status_enum"),
    )

    @property
    def slug(self) -> str:
        return self.skill.slug


class SkillAudit(TenantOwned, _Row, Base):
    __tablename__ = "skill_audit"

    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)

    __table_args__ = (Index("ix_skill_audit_target", "target_kind", "target_id", "created_at"),)
