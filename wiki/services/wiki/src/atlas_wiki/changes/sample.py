from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

from ..content import FileKind
from ..search import MarkdownText
from .model import FileDiff, Line, Part, PartOp, RowDiff, Sample

__all__ = ["sample_of"]

BEFORE = 14
SAME = 24
CHANGED = 60
MAX_PARTS = 12
_WORD = re.compile(r"[A-Za-z0-9_]+|\s+|.", re.DOTALL)
_HEADING = re.compile(r"\s{0,3}#{1,6}\s")
_ALIKE = 0.3


def sample_of(diff: FileDiff) -> Sample:
    if diff.cells:
        first = diff.cells[0]
        named = len({c.sheet for c in diff.cells} | {r.sheet for r in diff.rows}) > 1
        label = f"{first.sheet} {first.cell}" if named else first.cell
        return Sample(label, _joined(_cut("-", first.old), _cut("+", first.new)))
    if diff.rows:
        return Sample(None, [_row(diff.rows[0])])
    old, new = _first_change(diff)
    return Sample(None, _parts(old, new))


def _row(row: RowDiff) -> Part:
    return Part(row.op, _clip(" ".join(v for v in row.values if v), CHANGED))


def _first_change(diff: FileDiff) -> tuple[str, str]:
    markdown = diff.kind is FileKind.MARKDOWN
    headings: tuple[str, str] | None = None
    for block in _blocks(diff):
        old, new = _side(block, "-", markdown), _side(block, "+", markdown)
        if old == new:
            continue
        if not markdown or not all(_HEADING.match(x.text) for x in block if x.text.strip()):
            return old, new
        headings = headings or (old, new)
    return headings or ("", "")


def _blocks(diff: FileDiff) -> list[list[Line]]:
    out: list[list[Line]] = []
    for hunk in diff.hunks:
        block: list[Line] = []
        for line in hunk.lines:
            if line.op != " ":
                block.append(line)
            elif block:
                out.append(block)
                block = []
        if block:
            out.append(block)
    return out


def _side(block: Sequence[Line], op: PartOp, markdown: bool) -> str:
    texts = [line.text for line in block if line.op == op and line.text.strip()]
    if markdown:
        texts = [t for t in texts if not _HEADING.match(t)] or texts
        texts = [plain for t in texts if (plain := MarkdownText.plain(t))]
    return texts[0].strip() if texts else ""


def _parts(old: str, new: str) -> list[Part]:
    if not old or not new:
        return _joined(_cut("-", old), _cut("+", new))
    a, b = _WORD.findall(old), _WORD.findall(new)
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    if matcher.ratio() < _ALIKE:
        return _joined(_cut("-", old), _cut("+", new))
    parts: list[Part] = []
    codes = matcher.get_opcodes()
    for at, (tag, i1, i2, j1, j2) in enumerate(codes):
        before, after = "".join(a[i1:i2]), "".join(b[j1:j2])
        if tag != "equal":
            parts += _joined(_cut("-", before), _cut("+", after))
        elif at == 0:
            parts.append(Part(" ", f"…{after[-BEFORE:]}" if len(after) > BEFORE + 4 else after))
        else:
            parts.append(Part(" ", _clip(after, SAME)))
    return parts[:MAX_PARTS]


def _clip(raw: str, limit: int) -> str:
    text = raw.replace("\x00", "")
    return text if len(text) <= limit else f"{text[:limit]}…"


def _cut(op: PartOp, text: str) -> Part | None:
    return Part(op, _clip(text, CHANGED)) if text else None


def _joined(*parts: Part | None) -> list[Part]:
    return [p for p in parts if p is not None]
