from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from ..repo import TreeEntry

__all__ = ["ATTRIBUTES", "LARGE_BYTES", "LargeRules", "pointer", "pointer_of"]

ATTRIBUTES = ".gitattributes"
LARGE_BYTES = 5 * 1024 * 1024
_LFS_ID = re.compile(r"^[0-9a-f]{64}$")
_ESCAPED = re.compile(r"\\(.)")
_SPECIAL = re.compile(r"([\\*?\[\]])")


def pointer(sha256: str, size: int) -> bytes:
    return (
        f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha256}\nsize {size}\n"
    ).encode()


def pointer_of(entry: TreeEntry) -> bytes | None:
    return pointer(entry.blob_id, entry.size) if _LFS_ID.match(entry.blob_id) else None


@dataclass(frozen=True)
class LargeRules:
    text: str
    patterns: tuple[str, ...]

    @classmethod
    def parse(cls, text: str) -> LargeRules:
        found = []
        for line in text.splitlines():
            words = line.split()
            if len(words) > 1 and not line.startswith("#") and "filter=lfs" in words[1:]:
                plain = words[0].replace("[[:space:]]", " ")
                found.append(_ESCAPED.sub(lambda m: f"[{m[1]}]", plain))
        return cls(text, tuple(found))

    def covers(self, path: str) -> bool:
        name = PurePosixPath(path).name
        return any(
            fnmatchcase(path, p.lstrip("/")) if "/" in p else fnmatchcase(name, p)
            for p in self.patterns
        )

    def with_paths(self, paths: Iterable[str]) -> str:
        lines = [
            f"/{_SPECIAL.sub(r'\\\1', p).replace(' ', '[[:space:]]')} "
            "filter=lfs diff=lfs merge=lfs -text"
            for p in paths
        ]
        before = self.text if not self.text or self.text.endswith("\n") else f"{self.text}\n"
        return before + "".join(f"{line}\n" for line in lines)
