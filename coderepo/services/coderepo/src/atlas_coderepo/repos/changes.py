from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import PurePosixPath

from ..errors import Conflict, Invalid
from ..i18n import t
from ..instances import HostFile, HostWrite, WriteKind

__all__ = ["Change", "ChangeKind", "Write", "diff", "plan"]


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
class Write:
    path: str
    content: bytes | None = field(default=None, repr=False)
    expected: str | None = None
    from_path: str | None = None


def diff(old: Iterable[HostFile], new: Iterable[HostFile]) -> list[Change]:
    before = {f.path: f.blob_id for f in old}
    after = {f.path: f.blob_id for f in new}
    out = [
        Change(ChangeKind.MODIFIED, path, blob, path, before[path])
        for path, blob in after.items()
        if path in before and before[path] != blob
    ]
    gone: dict[str, list[str]] = {}
    for path, blob in sorted(before.items(), reverse=True):
        if path not in after:
            gone.setdefault(blob, []).append(path)
    for path, blob in sorted(after.items()):
        if path in before:
            continue
        if gone.get(blob):
            out.append(Change(ChangeKind.RENAMED, path, blob, gone[blob].pop(), blob))
        else:
            out.append(Change(ChangeKind.ADDED, path, blob))
    out += [
        Change(ChangeKind.DELETED, path, None, path, blob)
        for blob, paths in gone.items()
        for path in paths
    ]
    return sorted(out, key=lambda c: c.path)


_POINTER = re.compile(rb"version https://git-lfs\.github\.com/spec/v1\n")


def _checked(path: str) -> str:
    parts = PurePosixPath(path).parts
    clean = "/".join(parts)
    if not parts or clean != path or ".." in parts or ".git" in {p.lower() for p in parts}:
        raise Invalid("INVALID_PATH", t("repo.badPath", path=repr(path)), path=path)
    return path


def plan(files: Mapping[str, HostFile], writes: Sequence[Write]) -> list[HostWrite]:
    return [_planned(files, w) for w in writes]


def _planned(files: Mapping[str, HostFile], w: Write) -> HostWrite:
    path = _checked(w.path)
    source = _checked(w.from_path) if w.from_path else path
    now = files.get(source)
    if (now.blob_id if now else None) != w.expected:
        raise _stale(source)
    large = bool(w.content and _POINTER.match(w.content)) or (
        now is not None and now.blob_id != now.git_id
    )
    if source != path:
        if now is None or path in files:
            raise _stale(path)
        return HostWrite(WriteKind.RENAME, path, w.content, now.git_id, source, large)
    if now is None:
        if w.content is None:
            raise _stale(path)
        return HostWrite(WriteKind.CREATE, path, w.content, large=large)
    if w.content is None:
        return HostWrite(WriteKind.DELETE, path, None, now.git_id, large=large)
    return HostWrite(WriteKind.UPDATE, path, w.content, now.git_id, large=large)


def _stale(path: str) -> Conflict:
    return Conflict("FILE_STALE", t("repo.fileStale", path=path), path=path)
