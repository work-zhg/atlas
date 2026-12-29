from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from atlas_ucclient import Level

__all__ = [
    "EditDecision",
    "EditRefusal",
    "ProjectFacts",
    "ProjectStatus",
    "PushRule",
    "Visibility",
    "VisibleProjects",
    "decide",
]


class Visibility(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


class PushRule(StrEnum):
    WRITE = "write"
    OWNER = "owner"
    BLOCKED = "blocked"


class ProjectStatus(StrEnum):
    CREATING = "creating"
    READY = "ready"
    MISSING = "missing"


class EditRefusal(StrEnum):
    READ_ONLY = "read_only"
    PUSH_RULE = "push_rule"
    ARCHIVED = "archived"
    CREATING = "creating"
    REPO_MISSING = "repo_missing"
    GIT_DOWN = "git_down"

    @property
    def text(self) -> str:
        return _REFUSALS[self]


_REFUSALS = {
    EditRefusal.READ_ONLY: "你对这个项目是只读，不能修改；需要修改请联系项目的 Owner",
    EditRefusal.PUSH_RULE: "仓库限制了直接修改默认分支，请联系项目的 Owner",
    EditRefusal.ARCHIVED: "项目已归档，不能修改",
    EditRefusal.CREATING: "项目还没创建好，请稍后再试",
    EditRefusal.REPO_MISSING: "仓库不存在或无法访问，请联系项目的 Owner",
    EditRefusal.GIT_DOWN: "Git 服务连接失败，暂时不能修改",
}


class ProjectFacts(Protocol):
    @property
    def project_uuid(self) -> UUID: ...

    @property
    def visibility(self) -> Visibility: ...

    @property
    def push_rule(self) -> PushRule: ...

    @property
    def status(self) -> ProjectStatus: ...

    @property
    def archived_at(self) -> datetime | None: ...


@dataclass(frozen=True)
class EditDecision:
    level: Level
    reason: EditRefusal | None = None

    @property
    def allowed(self) -> bool:
        return self.reason is None


@dataclass(frozen=True)
class VisibleProjects:
    levels: dict[UUID, Level]
    type_level: Level = Level.NONE

    def level(self, project: UUID) -> Level:
        return max(self.levels.get(project, Level.NONE), self.type_level)

    def sees(self, project: ProjectFacts) -> bool:
        if project.visibility == Visibility.PUBLIC:
            return True
        return self.level(project.project_uuid) >= Level.READ

    def shared_with(self, other: VisibleProjects) -> VisibleProjects:
        both = {p: min(self.level(p), other.level(p)) for p in {*self.levels, *other.levels}}
        return VisibleProjects(
            {p: level for p, level in both.items() if level >= Level.READ},
            min(self.type_level, other.type_level),
        )


def decide(project: ProjectFacts, level: Level) -> EditDecision:
    if project.status == ProjectStatus.CREATING:
        return EditDecision(level, EditRefusal.CREATING)
    if project.status == ProjectStatus.MISSING:
        return EditDecision(level, EditRefusal.REPO_MISSING)
    if project.archived_at is not None:
        return EditDecision(level, EditRefusal.ARCHIVED)
    if level < Level.WRITE:
        return EditDecision(level, EditRefusal.READ_ONLY)
    if project.push_rule == PushRule.BLOCKED or (
        project.push_rule == PushRule.OWNER and level < Level.OWNER
    ):
        return EditDecision(level, EditRefusal.PUSH_RULE)
    return EditDecision(level)
