from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath

from ..repo import TreeEntry
from .kinds import FileKind, kind_of

__all__ = ["HOME_NAMES", "Head", "Tree"]

HOME_NAMES = ("首页.md", "Home.md", "README.md", "readme.md", "Readme.md")

_NUMBERS = re.compile(r"(\d+)")

type _Natural = list[tuple[int, int, str]]


@dataclass(frozen=True)
class Head:
    commit_id: str | None
    at: datetime
    stale: bool = False


def _natural(name: str) -> _Natural:
    parts = _NUMBERS.split(name.lower())
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p]


@dataclass(frozen=True)
class Tree:
    commit_id: str
    entries: Sequence[TreeEntry]

    def find(self, path: str) -> TreeEntry | None:
        return next((e for e in self.entries if e.path == path), None)

    def home(self) -> TreeEntry | None:
        at_root = {e.path: e for e in self.entries}
        return next((at_root[n] for n in HOME_NAMES if n in at_root), None)

    def markdown(self) -> list[TreeEntry]:
        return [e for e in self.shown() if kind_of(e.path) is FileKind.MARKDOWN]

    def shown(self) -> list[TreeEntry]:
        return [
            e
            for e in self.entries
            if not any(p.startswith(".") for p in PurePosixPath(e.path).parts)
        ]

    def ordered(self) -> list[TreeEntry]:
        home = self.home()

        def key(e: TreeEntry) -> tuple[bool, list[tuple[bool, _Natural]]]:
            parts = PurePosixPath(e.path).parts
            last = len(parts) - 1
            return e is not home, [(i == last, _natural(p)) for i, p in enumerate(parts)]

        return sorted(self.shown(), key=key)

    def dump(self) -> bytes:
        rows = [[e.path, e.blob_id, e.size] for e in self.entries]
        return json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()

    @classmethod
    def load(cls, commit_id: str, raw: bytes) -> Tree:
        return cls(commit_id, [TreeEntry(*row) for row in json.loads(raw)])
