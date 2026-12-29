from __future__ import annotations

import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from .git import Git

__all__ = ["EMPTY", "Changed", "Entry", "Trees"]

EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_GONE = "0" * 40
_POINTER = b"version https://git-lfs.github.com/spec/v1\n"
_HEADER = re.compile(rb"^([0-9a-f]+) (\w+) (\d+)\n")


@dataclass(frozen=True)
class Entry:
    mode: str
    blob: str


@dataclass(frozen=True)
class Changed:
    path: str | None
    old_path: str | None
    new: Entry | None
    old: Entry | None

    @property
    def shown(self) -> str:
        return self.path or self.old_path or ""

    @property
    def renamed(self) -> bool:
        return self.path is not None and self.old_path not in (None, self.path)

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(p for p in dict.fromkeys((self.old_path, self.path)) if p is not None)


class Trees:
    def __init__(self, git: Git) -> None:
        self._git = git

    def diff(self, old: str, new: str, *, renames: bool = True) -> list[Changed]:
        how = "-M" if renames else "--no-renames"
        raw = self._git.run("diff-tree", "-r", "-z", "--raw", "--no-abbrev", how, old, new)
        parts = iter(raw.decode(errors="surrogateescape").split("\0"))
        out: list[Changed] = []
        for head in parts:
            if not head.startswith(":"):
                continue
            was_mode, now_mode, was, now, status = head[1:].split(" ")
            path = next(parts)
            before, after = Entry(was_mode, was), Entry(now_mode, now)
            if status[0] == "A":
                out.append(Changed(path, None, after, None))
            elif status[0] == "D":
                out.append(Changed(None, path, None, before))
            elif status[0] == "R":
                out.append(Changed(next(parts), path, after, before))
            else:
                out.append(Changed(path, path, after, before))
        return out

    def files(self, tree: str) -> dict[str, Entry]:
        out: dict[str, Entry] = {}
        raw = self._git.run("ls-tree", "-r", "-z", "--full-tree", tree)
        for line in raw.decode(errors="surrogateescape").split("\0"):
            if line:
                about, path = line.split("\t", 1)
                mode, _, blob = about.split(" ")
                out[path] = Entry(mode, blob)
        return out

    def build(self, base: str, entries: Mapping[str, Entry | None]) -> str:
        if not entries:
            return self._git.text("rev-parse", f"{base}^{{tree}}")
        gone = [f"0 {_GONE}\t{path}" for path, entry in entries.items() if entry is None]
        kept = [f"{e.mode} {e.blob}\t{path}" for path, e in entries.items() if e is not None]
        lines = "".join(f"{line}\0" for line in [*gone, *kept])
        with tempfile.TemporaryDirectory(prefix="wiki-index-") as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            self._git.run("read-tree", base, env=env)
            data = lines.encode(errors="surrogateescape")
            self._git.run("update-index", "-z", "--index-info", data=data, env=env)
            return self._git.text("write-tree", env=env)

    def blobs(self, ids: Iterable[str]) -> dict[str, bytes]:
        wanted = list(dict.fromkeys(ids))
        if not wanted:
            return {}
        raw = self._git.run("cat-file", "--batch", data="".join(f"{i}\n" for i in wanted).encode())
        out: dict[str, bytes] = {}
        at = 0
        for blob in wanted:
            head = _HEADER.match(raw[at : at + 200])
            if head is None:
                at = raw.index(b"\n", at) + 1
                continue
            start = at + head.end()
            out[blob] = raw[start : start + int(head[3])]
            at = start + int(head[3]) + 1
        return out

    def store(self, data: bytes) -> str:
        return self._git.run("hash-object", "-w", "--stdin", data=data).decode().strip()

    @staticmethod
    def is_pointer(data: bytes) -> bool:
        return data.startswith(_POINTER)
