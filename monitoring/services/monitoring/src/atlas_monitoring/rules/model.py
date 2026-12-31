from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from .definition import RuleDef

__all__ = ["Rule", "RuleProgress", "RuleState", "RuleVersion", "split_views", "views_text"]


class RuleState(StrEnum):
    DRAFT = "draft"
    ON = "on"
    OFF = "off"


def views_text(names: Iterable[str]) -> str:
    return ",".join(sorted({*names}))


def split_views(text: str) -> frozenset[str]:
    return frozenset(filter(None, text.split(",")))


class Rule(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_rule"
    __table_args__ = (
        UniqueConstraint("tenant_uuid", "name", name="uk_mon_rule_name"),
        UniqueConstraint("tenant_uuid", "builtin_code", name="uk_mon_rule_builtin"),
        Index("ix_mon_rule_engine_state", "engine", "state"),
    )

    id: Mapped[int] = pk()
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    engine: Mapped[str] = mapped_column(Text, nullable=False)
    builtin_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(Text, default=RuleState.DRAFT.value, nullable=False)
    views: Mapped[str] = mapped_column(Text, default="", nullable=False)
    live_views: Mapped[str] = mapped_column(Text, default="", nullable=False)
    live_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    trouble: Mapped[str | None] = mapped_column(Text, nullable=True)
    trouble_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("trouble", "trouble_text")
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_uid: Mapped[str] = mapped_column(Text, default="", nullable=False)
    edited_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    @property
    def draft_definition(self) -> RuleDef | None:
        return RuleDef.model_validate(self.draft) if self.draft else None


class RuleVersion(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_rule_version"
    __table_args__ = (UniqueConstraint("rule_uuid", "version", name="uk_mon_rule_version"),)

    id: Mapped[int] = pk()
    version_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    views: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    changes = SpokenText("summary", "summary_text")
    author: Mapped[str] = mapped_column(Text, nullable=False)
    author_uid: Mapped[str] = mapped_column(Text, default="", nullable=False)

    def read(self) -> RuleDef:
        return RuleDef.model_validate(self.definition)


class RuleProgress(TenantOwned, Timestamps, Base):
    __tablename__ = "mon_rule_progress"
    __table_args__ = (Index("ix_mon_rule_progress_views", "views", "evaluated_at"),)

    id: Mapped[int] = pk()
    rule_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    views: Mapped[str] = mapped_column(Text, nullable=False)
    data_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_try_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")
