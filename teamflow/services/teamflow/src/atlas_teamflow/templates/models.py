from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import ArchiveStatus, Audited, Base, Keys, Stamped

__all__ = ["FlowTemplate", "TemplateDraft", "TemplateOrigin", "TemplateVersion"]


@dataclass(frozen=True)
class TemplateOrigin:
    market_template_uuid: UUID
    market_version: int


class FlowTemplate(TenantOwned, Keys, Audited, Base):
    __tablename__ = "tf_flow_template"

    team_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    icon: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[ArchiveStatus] = mapped_column(String(16), default="active", nullable=False)
    origin_market_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    origin_market_version: Mapped[int | None] = mapped_column(Integer)
    latest_version_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(UUIDType)
    source_thread: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "name", name="uq_tf_flow_template_name"),
        CheckConstraint("status IN ('active','archived')", name="status_enum"),
    )

    @property
    def origin(self) -> TemplateOrigin | None:
        if self.origin_market_uuid is None:
            return None
        return TemplateOrigin(self.origin_market_uuid, self.origin_market_version or 0)

    @origin.setter
    def origin(self, value: TemplateOrigin) -> None:
        self.origin_market_uuid = value.market_template_uuid
        self.origin_market_version = value.market_version


class TemplateDraft(TenantOwned, Keys, Base):
    __tablename__ = "tf_flow_template_draft"

    template_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_flow_template.uuid", ondelete="CASCADE"), unique=True, nullable=False
    )
    structure: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    base_version_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rev: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    editor: Mapped[UUID | None] = mapped_column(UUIDType)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class TemplateVersion(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_flow_template_version"

    template_uuid: Mapped[UUID] = mapped_column(ForeignKey("tf_flow_template.uuid"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    structure: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    published_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("template_uuid", "version_no", name="uq_tf_flow_template_version"),
    )
