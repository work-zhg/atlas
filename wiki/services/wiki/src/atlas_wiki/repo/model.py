from __future__ import annotations

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from atlas_ucclient import Level

from ..access import PushRule
from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable, WikiError
from ..i18n import t

__all__ = [
    "Author",
    "Change",
    "ChangeKind",
    "Commit",
    "CommitRequest",
    "FileStream",
    "FileWrite",
    "HeadResult",
    "Log",
    "RepoChoice",
    "RepoChoices",
    "RepoFault",
    "RepoHost",
    "RepoInfo",
    "RepoMember",
    "RepoPlan",
    "RepoRef",
    "SetResult",
    "TreeEntry",
    "repo_error",
]


class RepoFault(StrEnum):
    UNREACHABLE = "unreachable"
    MISSING = "missing"
    NOT_FOUND = "not_found"
    STALE = "stale"
    TOO_LARGE = "too_large"
    USED = "used"
    NOT_OWNER = "not_owner"
    REJECTED = "rejected"


def repo_error(fault: RepoFault, message: str = "") -> WikiError:
    match fault:
        case RepoFault.UNREACHABLE:
            return Unavailable("GIT_UNAVAILABLE", t("repo.connectFailed"))
        case RepoFault.MISSING:
            return Conflict("REPO_MISSING", t("repo.inaccessible"))
        case RepoFault.NOT_FOUND:
            return NotFound("FILE_NOT_FOUND", t("file.missing"))
        case RepoFault.STALE:
            return Conflict("FILE_STALE", t("repo.fileChanged"))
        case RepoFault.TOO_LARGE:
            return Invalid("PROJECT_TOO_LARGE", message or t("repo.tooMany"))
        case RepoFault.USED:
            return Conflict("REPO_USED", t("adopt.taken"))
        case RepoFault.NOT_OWNER:
            return Forbidden("NOT_REPO_OWNER", t("repo.ownerOnly"))
    return Invalid("REPO_REJECTED", message or t("repo.refused"))


@dataclass(frozen=True)
class RepoInfo:
    path: str
    default_branch: str
    clone_url: str
    ssh_url: str
    web_url: str
    open_to_all: bool = False
    rules_url: str = ""


@dataclass(frozen=True)
class HeadResult:
    commit: str | None = None
    fault: RepoFault | None = None


@dataclass(frozen=True)
class TreeEntry:
    path: str
    blob_id: str
    size: int


class ChangeKind(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    RENAMED = "renamed"
    DELETED = "deleted"


@dataclass(frozen=True)
class Change:
    kind: ChangeKind
    path: str
    blob_id: str | None = None
    old_path: str | None = None
    old_blob_id: str | None = None


@dataclass(frozen=True)
class Author:
    name: str
    email: str


@dataclass(frozen=True)
class Commit:
    commit_id: str
    parents: Sequence[str]
    author: Author
    at: datetime
    message: str
    request_id: str | None = None


@dataclass(frozen=True)
class Log:
    items: Sequence[Commit]
    more: bool


@dataclass(frozen=True)
class FileWrite:
    path: str
    content: bytes | None = field(default=None, repr=False)
    expected: str | None = None
    from_path: str | None = None


@dataclass(frozen=True)
class CommitRequest:
    request_id: UUID
    author: Author
    message: str
    writes: Sequence[FileWrite]


@dataclass(frozen=True)
class RepoMember:
    uid: UUID | None
    username: str
    level: Level
    role: str
    inherited: bool = False


@dataclass(frozen=True)
class SetResult:
    uid: UUID
    done: bool
    reason: str | None = None
    no_account: bool = False


@dataclass(frozen=True)
class RepoRef:
    instance_id: UUID
    remote_id: str


@dataclass(frozen=True)
class RepoChoice:
    ref: RepoRef
    instance_name: str
    path: str
    name: str
    description: str
    open_to_all: bool
    used: bool
    used_by: UUID | None


@dataclass(frozen=True)
class RepoChoices:
    items: Sequence[RepoChoice]
    more: bool
    notices: Sequence[str]


@dataclass(frozen=True)
class RepoPlan:
    path: str
    name: str
    open_to_all: bool
    push_rule: PushRule
    too_many_files: bool
    used: bool
    members: Sequence[RepoMember]


@dataclass(frozen=True)
class FileStream:
    size: int | None
    chunks: AsyncIterator[bytes]


class RepoHost(Protocol):
    async def create(self, project: UUID, name: str, description: str) -> RepoInfo: ...

    async def choices(self, uid: str, q: str, page: int) -> RepoChoices: ...

    async def plan(self, uid: str, ref: RepoRef) -> RepoPlan: ...

    async def adopt(self, project: UUID, uid: str, ref: RepoRef) -> RepoInfo: ...

    async def info(self, project: UUID) -> RepoInfo: ...

    async def push_rule(self, project: UUID) -> PushRule: ...

    async def forget(self, project: UUID) -> None: ...

    async def heads(self, projects: Collection[UUID]) -> dict[UUID, HeadResult]: ...

    async def tree(self, project: UUID, commit: str) -> list[TreeEntry]: ...

    def read(
        self, project: UUID, commit: str, path: str
    ) -> AbstractAsyncContextManager[FileStream]: ...

    async def changes(self, project: UUID, old: str, new: str) -> list[Change]: ...

    async def log(
        self, project: UUID, start: str, *, path: str | None = None, page: int = 1
    ) -> Log: ...

    async def store_large(
        self, project: UUID, sha256: str, size: int, chunks: AsyncIterator[bytes]
    ) -> None: ...

    async def commit(self, project: UUID, request: CommitRequest) -> str: ...

    async def members(self, project: UUID, *, inherited: bool = False) -> list[RepoMember]: ...

    async def set_members(self, project: UUID, wanted: Mapping[UUID, Level]) -> list[SetResult]: ...

    async def share_with_everyone(self, project: UUID, on: bool) -> None: ...

    async def open_account(self, project: UUID, uid: str) -> SetResult: ...

    async def drop_unlinked(self, project: UUID, username: str) -> None: ...

    async def aclose(self) -> None: ...
