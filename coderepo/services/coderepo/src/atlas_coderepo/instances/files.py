from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from .host import CodeHost

__all__ = [
    "FileHost",
    "HostAuthor",
    "HostCommit",
    "HostCommits",
    "HostFile",
    "HostRepo",
    "HostStream",
    "HostWrite",
    "PushRule",
    "WriteKind",
]


@dataclass(frozen=True)
class HostRepo:
    id: str
    path: str
    name: str
    default_branch: str
    web_url: str
    clone_url: str
    ssh_url: str
    empty: bool
    archived: bool
    open_to_all: bool = False
    rules_url: str = ""


class PushRule(StrEnum):
    WRITE = "write"
    OWNER = "owner"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class HostFile:
    path: str
    git_id: str
    blob_id: str
    size: int


@dataclass(frozen=True)
class HostAuthor:
    name: str
    email: str


@dataclass(frozen=True)
class HostCommit:
    id: str
    parents: list[str]
    author: HostAuthor
    at: datetime
    message: str


@dataclass(frozen=True)
class HostCommits:
    items: list[HostCommit]
    more: bool


class WriteKind(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    RENAME = "rename"
    DELETE = "delete"


@dataclass(frozen=True)
class HostWrite:
    kind: WriteKind
    path: str
    content: bytes | None = field(default=None, repr=False)
    git_id: str | None = None
    from_path: str | None = None
    large: bool = False


@dataclass(frozen=True)
class HostStream:
    size: int | None
    chunks: AsyncIterator[bytes]


class FileHost(CodeHost, Protocol):
    async def create_repo(self, owner: str, name: str, description: str) -> HostRepo | None: ...

    async def repo(self, repo_id: str) -> HostRepo: ...

    async def repo_at(self, path: str) -> HostRepo | None: ...

    async def head(self, path: str, branch: str) -> str | None: ...

    async def tree(self, path: str, commit: str, *, limit: int) -> list[HostFile] | None: ...

    def open_file(
        self, path: str, commit: str, file: str
    ) -> AbstractAsyncContextManager[HostStream]: ...

    async def commits(
        self, path: str, start: str, *, file: str | None = None, page: int = 1
    ) -> HostCommits: ...

    async def commit(
        self,
        path: str,
        branch: str,
        *,
        author: HostAuthor,
        message: str,
        writes: Sequence[HostWrite],
    ) -> str: ...

    async def protect_history(self, path: str, branch: str) -> None: ...

    async def push_rule(self, path: str, branch: str) -> PushRule: ...

    async def store_large(
        self, repo: HostRepo, sha256: str, size: int, chunks: AsyncIterator[bytes]
    ) -> None: ...

    async def notify_pushes(self, path: str, url: str, secret: str) -> None: ...
