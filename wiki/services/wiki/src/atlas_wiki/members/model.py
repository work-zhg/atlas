from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from atlas_ucclient import GrantLevel, GrantSubject
from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..access import Level
from ..db.base import Base, pk
from ..repo import RepoMember

__all__ = ["GitMembers", "InheritedRole", "MemberRow", "RoleSync", "SyncIssue", "SyncedMember"]


class _Updated:
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class RoleSync(TenantOwned, _Updated, Base):
    __tablename__ = "wk_role_sync"

    id: Mapped[int] = pk()
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    everyone_wanted: Mapped[bool] = mapped_column(nullable=False)
    everyone_applied: Mapped[bool] = mapped_column(default=False, nullable=False)
    one_by_one: Mapped[bool] = mapped_column(default=False, nullable=False)
    compared_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        Index("ix_wk_role_sync_compared", "compared_at"),
        Index("ix_wk_role_sync_checked", "checked_at"),
    )

    @property
    def level_for_everyone(self) -> Level:
        return Level.READ if self.everyone_wanted or self.everyone_applied else Level.NONE


class SyncedMember(TenantOwned, _Updated, Base):
    __tablename__ = "wk_synced_member"

    id: Mapped[int] = pk()
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    subject_uid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    wanted: Mapped[GrantLevel | None] = mapped_column(String(8), nullable=True)
    applied: Mapped[GrantLevel | None] = mapped_column(String(8), nullable=True)
    visitor: Mapped[bool] = mapped_column(default=False, nullable=False)
    waiting: Mapped[bool] = mapped_column(default=False, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")
    retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        Index("uk_wk_synced_member", "project_uuid", "subject_uid", unique=True),
        Index("ix_wk_synced_member_retry", "retry_at"),
    )

    @property
    def in_sync(self) -> bool:
        return self.wanted == self.applied

    @property
    def can_pull(self) -> bool:
        return self.applied is not None and self.in_sync

    @property
    def wanted_level(self) -> Level:
        return Level.of(self.wanted)


@dataclass(frozen=True)
class MemberRow:
    grant_id: str
    subject: GrantSubject
    level: GrantLevel
    include_sub: bool


@dataclass(frozen=True)
class InheritedRole:
    uid: UUID
    name: str
    level: Level


@dataclass(frozen=True)
class GitMembers:
    rules_url: str
    unlinked: list[RepoMember]
    inherited: list[InheritedRole]


@dataclass(frozen=True)
class SyncIssue:
    uid: UUID
    name: str
    leaving: bool
    error: str | None
