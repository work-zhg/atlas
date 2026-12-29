from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from atlas_gitdoc import CommitMessage

from ..content import FileKind
from ..repo import ChangeKind, Commit

__all__ = [
    "CellDiff",
    "CommitDiff",
    "Cursor",
    "Done",
    "FileDiff",
    "HistoryEntry",
    "HistoryPage",
    "Hunk",
    "Line",
    "Part",
    "PartOp",
    "RowDiff",
    "RowOp",
    "Sample",
    "Staged",
    "StagedUse",
    "Way",
]


class Way(StrEnum):
    LINES = "lines"
    CELLS = "cells"
    SIZE = "size"


@dataclass(frozen=True)
class Staged:
    id: str
    name: str
    size: int


@dataclass(frozen=True)
class StagedUse:
    id: str
    name: str
    expected: str | None = None


@dataclass(frozen=True)
class Done:
    commit_id: str
    path: str | None = None
    updated_links: Sequence[str] = ()


@dataclass(frozen=True)
class HistoryEntry:
    commit_id: str
    author: str
    at: datetime
    title: str
    edited_by: str | None
    source: str | None
    local: bool
    reverts: str | None
    path: str | None = None

    @classmethod
    def of(cls, commit: Commit, path: str | None = None) -> HistoryEntry:
        said = CommitMessage.parse(commit.message)
        return cls(
            commit.commit_id,
            commit.author.name,
            commit.at,
            said.title,
            said.edited_by,
            said.source,
            commit.request_id is None and said.edited_by is None,
            said.reverts,
            path,
        )


@dataclass(frozen=True)
class Cursor:
    start: str
    path: str | None
    page: int = 1

    def dump(self) -> str:
        raw = json.dumps([self.start, self.path, self.page], ensure_ascii=False)
        return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")

    @classmethod
    def load(cls, text: str) -> Cursor | None:
        try:
            start, path, page = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
        except (ValueError, TypeError):
            return None
        if not isinstance(start, str) or not isinstance(page, int) or page < 1:
            return None
        return cls(start, path if isinstance(path, str) else None, page)


@dataclass(frozen=True)
class HistoryPage:
    items: Sequence[HistoryEntry]
    next: str | None


type PartOp = Literal[" ", "+", "-"]
type RowOp = Literal["+", "-"]


@dataclass(frozen=True)
class Line:
    op: PartOp
    text: str
    marks: Sequence[tuple[int, int]] = ()


@dataclass(frozen=True)
class Hunk:
    lines: Sequence[Line]
    old_start: int
    new_start: int
    label: str | None = None


@dataclass(frozen=True)
class CellDiff:
    sheet: str
    cell: str
    old: str
    new: str


@dataclass(frozen=True)
class RowDiff:
    sheet: str
    op: RowOp
    row: int
    values: Sequence[str]


@dataclass(frozen=True)
class Part:
    op: PartOp
    text: str


@dataclass(frozen=True)
class Sample:
    label: str | None
    parts: Sequence[Part]


@dataclass(frozen=True)
class FileDiff:
    path: str
    old_path: str | None
    kind: FileKind
    change: ChangeKind
    way: Way
    old_size: int | None
    new_size: int | None
    added: int = 0
    removed: int = 0
    hunks: Sequence[Hunk] = ()
    cells: Sequence[CellDiff] = ()
    rows: Sequence[RowDiff] = ()
    truncated: bool = False
    format_only: bool = False


@dataclass(frozen=True)
class CommitDiff:
    entry: HistoryEntry
    parent: str | None
    files: Sequence[FileDiff]
    total: int
