from __future__ import annotations

import hashlib
import zlib
from base64 import b85encode
from collections.abc import Iterable, Iterator
from itertools import batched

from ..files import HostWrite, WriteKind

__all__ = ["git_patch"]

_NONE = "0" * 40
_LINE = 52
_MODE = "100644"


def _object_id(content: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(content) + content, usedforsecurity=False).hexdigest()


def _quoted(path: str) -> str:
    out = []
    for b in path.encode():
        if b in b'"\\':
            out.append(f"\\{chr(b)}")
        elif 32 <= b < 127:
            out.append(chr(b))
        else:
            out.append(f"\\{b:03o}")
    return "".join(out)


def _names(old: str, new: str) -> str:
    return f'diff --git "a/{_quoted(old)}" "b/{_quoted(new)}"'


def _literal(content: bytes) -> Iterator[str]:
    yield "GIT binary patch"
    yield f"literal {len(content)}"
    for some in batched(zlib.compress(content), _LINE, strict=False):
        line = bytes(some)
        size = chr(ord("A") + len(line) - 1 if len(line) <= 26 else ord("a") + len(line) - 27)
        yield size + b85encode(line, pad=True).decode()
    yield ""


def _put(path: str, old: str | None, content: bytes) -> Iterator[str]:
    yield _names(path, path)
    if old is None:
        yield f"new file mode {_MODE}"
        yield f"index {_NONE}..{_object_id(content)}"
    else:
        yield f"index {old}..{_object_id(content)} {_MODE}"
    yield from _literal(content)


def _delete(path: str, old: str) -> Iterator[str]:
    yield _names(path, path)
    yield f"deleted file mode {_MODE}"
    yield f"index {old}..{_NONE}"
    yield from _literal(b"")


def _move(old: str, new: str) -> Iterator[str]:
    yield _names(old, new)
    yield "similarity index 100%"
    yield f'rename from "{_quoted(old)}"'
    yield f'rename to "{_quoted(new)}"'


def _lines(w: HostWrite) -> Iterator[str]:
    match w.kind:
        case WriteKind.DELETE:
            yield from _delete(w.path, w.git_id or _NONE)
        case WriteKind.RENAME if w.content is None:
            yield from _move(w.from_path or w.path, w.path)
        case WriteKind.RENAME:
            yield from _delete(w.from_path or w.path, w.git_id or _NONE)
            yield from _put(w.path, None, w.content or b"")
        case _:
            yield from _put(w.path, w.git_id, w.content or b"")


def git_patch(writes: Iterable[HostWrite]) -> str:
    return "\n".join(line for w in writes for line in _lines(w)) + "\n"
