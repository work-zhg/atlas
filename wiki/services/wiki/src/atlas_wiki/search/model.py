from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import BigInteger, Index, String, Text, text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from ..access import VisibleProjects
from ..content import FileKind
from ..db.base import Base, pk

__all__ = ["Document", "Hit", "ProjectFigures", "ProjectHit", "ProjectIndex", "SearchQuery"]


class ProjectIndex(TenantOwned, Base):
    __tablename__ = "wk_index"

    id: Mapped[int] = pk()
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    wanted_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    indexed_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    moved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        Index(
            "ix_wk_index_behind",
            "updated_at",
            postgresql_where=text("wanted_commit IS DISTINCT FROM indexed_commit"),
        ),
    )

    def behind(self) -> bool:
        return self.wanted_commit != self.indexed_commit


class Document(TenantOwned, Base):
    __tablename__ = "wk_document"

    id: Mapped[int] = pk()
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    blob_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[FileKind] = mapped_column(String(16), nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    whole: Mapped[bool] = mapped_column(nullable=False)
    name_terms: Mapped[str] = mapped_column(TSVECTOR, nullable=False)
    body_terms: Mapped[str] = mapped_column(TSVECTOR, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        Index("uk_wk_document", "project_uuid", "path", unique=True),
        Index("ix_wk_document_name", "name_terms", postgresql_using="gin"),
        Index("ix_wk_document_body", "body_terms", postgresql_using="gin"),
    )


@dataclass(frozen=True)
class SearchQuery:
    words: list[str]
    visible: VisibleProjects
    project: UUID | None = None

    @property
    def longest(self) -> str:
        return max(self.words, key=len, default="")


@dataclass(frozen=True)
class Hit:
    project_uuid: UUID
    project_name: str
    path: str
    kind: FileKind
    snippet: str
    in_name: bool


@dataclass(frozen=True)
class ProjectFigures:
    files: int
    changed_at: datetime


@dataclass(frozen=True)
class ProjectHit:
    project_uuid: UUID
    name: str
    description: str
