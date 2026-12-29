from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .merge import merge

__all__ = ["FileChange", "FileEdit", "RevertPlan", "RevertPlanner"]


@dataclass(frozen=True)
class FileChange:
    path: str | None
    old_path: str | None
    before: bytes | None = field(default=None, repr=False)
    after: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class FileEdit:
    path: str
    content: bytes | None = field(default=None, repr=False)
    from_path: str | None = None


@dataclass(frozen=True)
class RevertPlan:
    edits: Sequence[FileEdit]
    blocked: Sequence[str]


class RevertPlanner:
    @classmethod
    def plan(
        cls,
        changes: Sequence[FileChange],
        now: Mapping[str, bytes],
        moved: Mapping[str, str] | None = None,
    ) -> RevertPlan:
        edits: list[FileEdit] = []
        blocked: list[str] = []
        leaving = {c.path for c in changes if c.path is not None and c.path != c.old_path}
        for change in changes:
            path = change.path
            at = (moved or {}).get(path, path) if path is not None else None
            shown = path or change.old_path or ""
            if change.old_path not in (None, path) and at != path:
                blocked.append(shown)
                continue
            back = change.old_path
            if back is not None and back != path and back in now and back not in leaving:
                if path is not None or now[back] != change.before:
                    blocked.append(back)
                continue
            content = cls._content(change, now.get(at) if at is not None else None)
            if content is _BLOCKED:
                blocked.append(shown)
            elif (edit := cls._edit(change, at, content, now)) is not None:
                edits.append(edit)
        return RevertPlan([], blocked) if blocked else RevertPlan(edits, [])

    @staticmethod
    def _content(change: FileChange, now: bytes | None) -> bytes | None:
        if change.path is None:
            return change.before
        if change.old_path is None:
            return None if now is None or now == change.after else _BLOCKED
        if now is None or change.after is None or change.before is None:
            return _BLOCKED
        merged = merge(change.after, now, change.before)
        return _BLOCKED if merged is None else merged

    @staticmethod
    def _edit(
        change: FileChange, at: str | None, content: bytes | None, now: Mapping[str, bytes]
    ) -> FileEdit | None:
        if change.old_path is None:
            return FileEdit(at) if at is not None and at in now else None
        if at is None:
            return FileEdit(change.old_path, content)
        if change.path == change.old_path:
            return None if content == now[at] else FileEdit(at, content)
        return FileEdit(change.old_path, None if content == now[at] else content, at)


_BLOCKED = b"\x00blocked"
