from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from .kinds import HostKind

__all__ = [
    "PROJECTS_PAGE",
    "CodeHost",
    "HostGroup",
    "HostInfo",
    "HostKey",
    "HostMember",
    "HostProject",
    "HostProjects",
    "HostShare",
    "HostUser",
    "HostUserPage",
    "InviteState",
    "ProjectKind",
    "ProjectRef",
    "UserSpec",
]


class ProjectKind(StrEnum):
    PROJECT = "project"
    GROUP = "group"


@dataclass(frozen=True)
class ProjectRef:
    kind: ProjectKind
    id: str


@dataclass(frozen=True)
class HostInfo:
    kind: HostKind
    version: str
    holder: str
    is_admin: bool
    scopes: list[str] | None = None
    ssh_endpoint: str | None = None
    expires_at: date | None = None
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class HostUser:
    id: str
    username: str
    name: str = ""
    email: str | None = None
    blocked: bool = False
    external: bool = False


@dataclass(frozen=True)
class HostUserPage:
    items: list[HostUser]
    more: bool


class InviteState(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    GONE = "gone"


@dataclass(frozen=True)
class UserSpec:
    username: str
    email: str
    name: str
    external: bool = False


@dataclass(frozen=True)
class HostKey:
    id: str
    title: str
    key: str
    created_at: datetime | None = None


@dataclass(frozen=True)
class HostGroup:
    id: str
    path: str


@dataclass(frozen=True)
class HostShare:
    group_id: str
    path: str
    max_role: str


@dataclass(frozen=True)
class HostProject:
    ref: ProjectRef
    path: str
    name: str = ""
    description: str = ""
    web_url: str = ""
    open_to_all: bool = False
    ancestors: list[HostGroup] = field(default_factory=list)
    shares: list[HostShare] = field(default_factory=list)


PROJECTS_PAGE = 50


@dataclass(frozen=True)
class HostProjects:
    items: list[HostProject]
    has_more: bool


@dataclass(frozen=True)
class HostMember:
    user_id: str
    username: str
    role: str
    expires_on: date | None = None
    blocked: bool = False


class CodeHost(Protocol):
    kind: HostKind

    async def info(self) -> HostInfo: ...

    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage: ...

    async def all_users(self) -> list[HostUser]: ...

    async def user(self, user_id: str) -> HostUser | None: ...

    async def create_user(self, spec: UserSpec) -> HostUser: ...

    async def block_user(self, user_id: str) -> None: ...

    async def invite(self, username: str) -> HostUser: ...

    async def invite_state(self, user_id: str) -> InviteState: ...

    async def keys(self, user_id: str) -> list[HostKey]: ...

    async def add_key(self, user_id: str, title: str, key: str) -> HostKey: ...

    async def delete_key(self, user_id: str, key_id: str) -> None: ...

    async def key_holder(self, fingerprint: str) -> HostUser | None: ...

    async def projects(
        self,
        kind: ProjectKind,
        page: int = 1,
        q: str | None = None,
        manageable_by: str | None = None,
    ) -> HostProjects: ...

    async def project(self, ref: ProjectRef) -> HostProject: ...

    async def members(self, ref: ProjectRef, *, effective: bool) -> list[HostMember]: ...

    async def group_members(
        self, group_id: str, *, effective: bool = False
    ) -> list[HostMember]: ...

    async def member(
        self, ref: ProjectRef, user_id: str, *, effective: bool = True
    ) -> HostMember | None: ...

    async def put_member(
        self, ref: ProjectRef, user_id: str, role: str, expires_on: date | None
    ) -> None: ...

    async def remove_member(self, ref: ProjectRef, user_id: str) -> None: ...
