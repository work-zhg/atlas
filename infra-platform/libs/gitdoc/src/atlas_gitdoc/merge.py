from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

__all__ = ["is_text", "merge", "touched_by"]


@dataclass(frozen=True)
class _Edit:
    start: int
    end: int
    lines: tuple[bytes, ...]


def is_text(data: bytes) -> bool:
    return b"\x00" not in data and not data.startswith(b"%PDF")


def _lines(data: bytes) -> list[bytes]:
    return data.splitlines(keepends=True) if b"\n" in data else [data] if data else []


def _edits(old: list[bytes], new: list[bytes]) -> list[_Edit]:
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    matcher = SequenceMatcher(None, old[head : len(old) - tail], new[head : len(new) - tail])
    out = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i2 - i1 == j2 - j1:
            out += [
                _Edit(head + i1 + n, head + i1 + n + 1, (new[head + j1 + n],))
                for n in range(i2 - i1)
            ]
        else:
            out.append(_Edit(head + i1, head + i2, tuple(new[head + j1 : head + j2])))
    return out


def _clash(a: _Edit, b: _Edit) -> bool:
    if a.start == a.end and b.start == b.end:
        return a.start == b.start
    if a.start == a.end:
        return b.start < a.start < b.end
    if b.start == b.end:
        return a.start < b.start < a.end
    return max(a.start, b.start) < min(a.end, b.end)


def merge(base: bytes, ours: bytes, theirs: bytes) -> bytes | None:
    if ours in (base, theirs):
        return theirs
    if theirs == base:
        return ours
    if not (is_text(base) and is_text(ours) and is_text(theirs)):
        return None
    old = _lines(base)
    mine, other = _edits(old, _lines(ours)), _edits(old, _lines(theirs))
    shared = set(mine) & set(other)
    mine = [e for e in mine if e not in shared]
    if any(_clash(a, b) for a in mine for b in other if b not in shared):
        return None
    out: list[bytes] = []
    at = 0
    for edit in sorted({*mine, *other}, key=lambda e: (e.start, e.end)):
        if edit.start < at:
            return None
        out += old[at : edit.start]
        out += edit.lines
        at = edit.end
    return b"".join(out + old[at:])


def touched_by(before: bytes, after: bytes, later: Sequence[bytes]) -> list[int]:
    if not all(map(is_text, (before, after, *later))):
        return list(range(len(later)))
    was = _lines(after)
    regions = [(e.start, e.end) for e in _edits(was, _lines(before))]
    found = []
    for index, data in enumerate(later):
        now = _lines(data)
        edits = _edits(was, now)
        if any(_clash(_Edit(s, e, ()), edit) for s, e in regions for edit in edits):
            found.append(index)
        regions = [_shifted(region, edits) for region in regions]
        was = now
    return found


def _shifted(region: tuple[int, int], edits: list[_Edit]) -> tuple[int, int]:
    start, end = region
    first, last = start, end
    for edit in edits:
        grown = len(edit.lines) - (edit.end - edit.start)
        if _clash(_Edit(start, end, ()), edit):
            first += min(0, edit.start - start)
            last += grown + max(0, edit.end - end)
        elif edit.end <= start:
            first += grown
            last += grown
    return first, max(first, last)
