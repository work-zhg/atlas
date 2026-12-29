from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from atlas_ucclient import GrantLevel
from sqlalchemy import Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..access import Level, ProjectStatus, PushRule, Visibility
from ..content import Head
from ..db.base import Base, Timestamps, pk

__all__ = ["Adopting", "Checkout", "CreateStep", "Origin", "Project"]


class Origin(StrEnum):
    CREATED = "created"
    ADOPTED = "adopted"


class CreateStep(StrEnum):
    GRANT = "grant"
    REPO = "repo"
    FIRST_COMMIT = "first_commit"
    IMPORT = "import"


_STEPS = {
    Origin.CREATED: (CreateStep.GRANT, CreateStep.REPO, CreateStep.FIRST_COMMIT),
    Origin.ADOPTED: (CreateStep.GRANT, CreateStep.REPO, CreateStep.IMPORT),
}


class Adopting(TypedDict):
    instance_id: str
    remote_id: str
    members: dict[str, GrantLevel]


def _after(origin: Origin, step: CreateStep) -> CreateStep | None:
    steps = _STEPS[origin]
    rest = steps[steps.index(step) + 1 :]
    return rest[0] if rest else None


@dataclass(frozen=True)
class Checkout:
    project_uuid: UUID
    name: str
    level: Level
    clone_url: str
    ssh_url: str
    branch: str


class Project(TenantOwned, Timestamps, Base):
    __tablename__ = "wk_project"

    id: Mapped[int] = pk()
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    visibility: Mapped[Visibility] = mapped_column(String(16), nullable=False)
    origin: Mapped[Origin] = mapped_column(String(16), nullable=False)
    adopting: Mapped[Adopting | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    repo_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_branch: Mapped[str] = mapped_column(Text, default="main", nullable=False)
    push_rule: Mapped[PushRule] = mapped_column(String(16), default=PushRule.WRITE, nullable=False)
    status: Mapped[ProjectStatus] = mapped_column(String(16), nullable=False)
    step: Mapped[CreateStep | None] = mapped_column(String(16), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    last_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_commit_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (Index("ix_wk_project_list", "tenant_uuid", "archived_at", "name"),)

    problem = SpokenText("error", "error_text")

    @property
    def adopted(self) -> bool:
        return self.origin == Origin.ADOPTED

    @property
    def removable(self) -> bool:
        stopped = self.adopted and self.status == ProjectStatus.CREATING and self.error is not None
        return stopped or self.status == ProjectStatus.MISSING

    @property
    def ready(self) -> bool:
        return self.status == ProjectStatus.READY

    @property
    def last_head(self) -> Head | None:
        if self.last_commit is None or self.last_commit_at is None:
            return None
        return Head(self.last_commit, self.last_commit_at)

    def advance(self) -> None:
        if self.step is None:
            return
        self.step, self.problem = _after(Origin(self.origin), CreateStep(self.step)), None
        if self.step is None:
            self.status = ProjectStatus.READY

    def fail(self, reason: str) -> None:
        self.problem = reason

    def archive(self, on: bool) -> None:
        self.archived_at = utcnow() if on else None
