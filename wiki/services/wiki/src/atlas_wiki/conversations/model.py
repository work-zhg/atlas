from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..access import VisibleProjects
from ..changes import FileDiff, PartOp, Standing, sample_of
from ..content import FileKind
from ..db.base import Base, pk
from ..projects import Project
from ..repo import ChangeKind

__all__ = [
    "ChangedFile",
    "ConversationChange",
    "ConversationChanges",
    "ConversationProject",
    "SamplePart",
]


class SamplePart(TypedDict):
    op: PartOp
    text: str


class ChangedFile(TypedDict):
    path: str
    old_path: str | None
    kind: FileKind
    change: ChangeKind
    added: int
    removed: int
    label: str | None
    sample: list[SamplePart]


def changed_file(diff: FileDiff) -> ChangedFile:
    sample = sample_of(diff)
    return {
        "path": diff.path,
        "old_path": diff.old_path,
        "kind": diff.kind,
        "change": diff.change,
        "added": diff.added,
        "removed": diff.removed,
        "label": sample.label,
        "sample": [{"op": p.op, "text": p.text} for p in sample.parts],
    }


class ConversationProject(TenantOwned, Base):
    __tablename__ = "wk_conversation_project"

    id: Mapped[int] = pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    seen_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prepared_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        Index("uk_wk_conversation_project", "thread_uuid", "project_uuid", unique=True),
        Index("ix_wk_conversation_project_project", "project_uuid"),
    )


class ConversationChange(TenantOwned, Base):
    __tablename__ = "wk_conversation_change"

    id: Mapped[int] = pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    commit_id: Mapped[str] = mapped_column(String(64), nullable=False)
    at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    edited_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    reverts: Mapped[str | None] = mapped_column(String(64), nullable=True)
    undone_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    restored_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    files: Mapped[list[ChangedFile]] = mapped_column(JSONB, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        Index("uk_wk_conversation_change", "thread_uuid", "project_uuid", "commit_id", unique=True),
        Index("ix_wk_conversation_change_project", "project_uuid"),
    )

    @property
    def standing(self) -> Standing:
        return Standing(self.commit_id, self.undone_by, self.restored_by)

    def stand(self, now: Standing) -> None:
        self.undone_by, self.restored_by = now.undone_by, now.restored_by


@dataclass(frozen=True)
class ConversationChanges:
    projects: Sequence[Project]
    changes: Sequence[ConversationChange]
    hidden: Sequence[datetime]
    visible: VisibleProjects
