from __future__ import annotations

import posixpath
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from .stop import Stop
from .tree import Changed

__all__ = ["ChangeScope"]

_TEMPORARY = (
    "~$*",
    ".~lock.*#",
    "*.tmp",
    "*.swp",
    "*.pyc",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
)
_FOLDERS = {"__pycache__", ".ipynb_checkpoints", "node_modules", ".venv"}
_OFFICE = {".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt"}
_CONVERTED = {".pdf", ".html", ".txt", ".png", ".jpg", ".csv"}


@dataclass(frozen=True)
class ChangeScope:
    allowed: tuple[str, ...] | None = None

    @classmethod
    def of(cls, root: str, only: Sequence[str]) -> ChangeScope:
        if not only:
            return cls()
        found = []
        for given in only:
            path = posixpath.normpath(given)
            if path.startswith("/"):
                path = posixpath.relpath(path, root)
            if path == "." or path.startswith(".."):
                raise Stop(f"--only 里写的是项目里的文件或文件夹，「{given}」不在这个项目里")
            found.append(path)
        return cls(tuple(found))

    def split(
        self, changed: Sequence[Changed], present: Collection[str]
    ) -> tuple[list[Changed], list[Changed]]:
        kept: list[Changed] = []
        left: list[Changed] = []
        for change in changed:
            taken = self._covers(change) and not self._temporary(change, present)
            (kept if taken else left).append(change)
        return kept, left

    def _covers(self, change: Changed) -> bool:
        if self.allowed is None:
            return True
        return any(p == a or p.startswith(f"{a}/") for p in change.paths for a in self.allowed)

    def _temporary(self, change: Changed, present: Collection[str]) -> bool:
        if change.old_path is not None or change.path is None:
            return False
        path = PurePosixPath(change.path)
        if _FOLDERS & set(path.parts) or any(fnmatchcase(path.name, t) for t in _TEMPORARY):
            return True
        if change.path in (self.allowed or ()) or path.suffix.lower() not in _CONVERTED:
            return False
        return any(str(path.with_suffix(end)) in present for end in _OFFICE)
