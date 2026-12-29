from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import zip_longest

import atlas_doctext as doctext
from openpyxl.utils import get_column_letter

from ..content import FileKind
from ..i18n import t
from ..params import Limits
from ..preview import csv_rows, read_sheets
from .model import CellDiff, Hunk, Line, RowDiff, Way

__all__ = ["Compared", "compare"]

logger = logging.getLogger(__name__)

CONTEXT = 3
MAX_LINES = 2000
MAX_CELLS = 500
MAX_ROWS = 200
_WORD = re.compile(r"[A-Za-z0-9_]+|\s+|.", re.DOTALL)
_LONG_LINE = 2000
_ALIKE = 0.3


@dataclass(frozen=True)
class Compared:
    way: Way
    added: int = 0
    removed: int = 0
    hunks: Sequence[Hunk] = ()
    cells: Sequence[CellDiff] = ()
    rows: Sequence[RowDiff] = ()
    truncated: bool = False
    format_only: bool = False


type _Page = tuple[str | None, list[str]]
type _Spans = list[tuple[int, int]]
type _Row = tuple[str, ...]
type _Grid = dict[str, list[_Row]]
type _Pair = tuple[int | None, int | None]


def _marks(old: str, new: str) -> tuple[_Spans, _Spans]:
    if max(len(old), len(new)) > _LONG_LINE:
        return [], []
    a, b = _WORD.findall(old), _WORD.findall(new)
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    if matcher.ratio() < _ALIKE:
        return [], []
    before, after, i, j = [], [], 0, 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left, right = len("".join(a[i1:i2])), len("".join(b[j1:j2]))
        if tag != "equal" and left:
            before.append((i, i + left))
        if tag != "equal" and right:
            after.append((j, j + right))
        i, j = i + left, j + right
    return before, after


def _changed(before: list[str], after: list[str]) -> list[Line]:
    pairs = [_marks(a, b) for a, b in zip(before, after, strict=False)]
    old = [pairs[n][0] if n < len(pairs) else [] for n in range(len(before))]
    new = [pairs[n][1] if n < len(pairs) else [] for n in range(len(after))]
    return [
        *(Line("-", text, marks) for text, marks in zip(before, old, strict=True)),
        *(Line("+", text, marks) for text, marks in zip(after, new, strict=True)),
    ]


def _hunks(old: list[str], new: list[str], label: str | None) -> list[Hunk]:
    out = []
    for group in SequenceMatcher(None, old, new).get_grouped_opcodes(CONTEXT):
        lines: list[Line] = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                lines += [Line(" ", text) for text in old[i1:i2]]
            else:
                lines += _changed(old[i1:i2], new[j1:j2])
        out.append(Hunk(lines, group[0][1] + 1, group[0][3] + 1, label))
    return out


def _pages(old: list[_Page], new: list[_Page], *, office: bool) -> Compared:
    nothing: _Page = (None, [])
    hunks: list[Hunk] = []
    for (label, before), (other, after) in zip_longest(old, new, fillvalue=nothing):
        hunks += _hunks(before, after, label or other)
    ops = [line.op for h in hunks for line in h.lines]
    kept, left = [], MAX_LINES
    for hunk in hunks:
        if left <= 0:
            break
        kept.append(Hunk(hunk.lines[:left], hunk.old_start, hunk.new_start, hunk.label))
        left -= len(hunk.lines)
    return Compared(
        Way.LINES,
        added=ops.count("+"),
        removed=ops.count("-"),
        hunks=kept,
        truncated=len(ops) > MAX_LINES,
        format_only=office and not hunks,
    )


def _shown(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def _text(data: bytes, limits: Limits) -> list[_Page]:
    return [(None, doctext.decode_text(data).splitlines())]


def _word(data: bytes, limits: Limits) -> list[_Page]:
    sections = doctext.extract_docx(data) if data else []
    return [(None, [line for s in sections for line in _shown(s.text)])]


def _slides(data: bytes, limits: Limits) -> list[_Page]:
    sections = doctext.extract_pptx(data) if data else []
    texts = {s.page: _shown(s.text) for s in sections if s.page is not None}
    return [(t("compare.page", n=n), texts.get(n, [])) for n in range(1, max(texts, default=0) + 1)]


def _csv(data: bytes, limits: Limits) -> tuple[_Grid, bool]:
    return {"": [_row(r) for r in csv_rows(data)]}, False


def _sheets(data: bytes, limits: Limits) -> tuple[_Grid, bool]:
    if not data:
        return {}, False
    sheets = read_sheets(data, limits.sheet_rows, limits.sheet_cols)
    return {s.name: [_row(r) for r in s.rows] for s in sheets}, any(s.truncated for s in sheets)


def _row(cells: Sequence[str]) -> _Row:
    filled = len(cells)
    while filled and not cells[filled - 1]:
        filled -= 1
    return tuple(cells[:filled])


def _paired(old: Sequence[_Row], new: Sequence[_Row]) -> list[_Pair]:
    names = [[r[0] if r else "" for r in rows] for rows in (old, new)]
    same = SequenceMatcher(None, names[0], names[1], autojunk=False)
    pairs: list[_Pair] = []
    at, to = 0, 0
    for i, j, size in same.get_matching_blocks():
        if i - at == j - to:
            pairs += zip(range(at, i), range(to, j), strict=True)
        else:
            pairs += [(n, None) for n in range(at, i)] + [(None, n) for n in range(to, j)]
        pairs += [(i + n, j + n) for n in range(size)]
        at, to = i + size, j + size
    return pairs


def _aligned(old: Sequence[_Row], new: Sequence[_Row]) -> Iterator[_Pair]:
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            for i, j in _paired(old[i1:i2], new[j1:j2]):
                yield i1 + i if i is not None else None, j1 + j if j is not None else None


def _cells(old: tuple[_Grid, bool], new: tuple[_Grid, bool], *, office: bool) -> Compared:
    (before, cut), (after, cut_too) = old, new
    cells: list[CellDiff] = []
    rows: list[RowDiff] = []
    added = removed = 0
    for sheet in dict.fromkeys([*before, *after]):
        a, b = before.get(sheet, []), after.get(sheet, [])
        for i, j in _aligned(a, b):
            left, right = a[i] if i is not None else (), b[j] if j is not None else ()
            added, removed = added + bool(right), removed + bool(left)
            if j is not None and i is not None:
                cells += _changed_cells(sheet, j, left, right)
            elif j is not None and right:
                rows.append(RowDiff(sheet, "+", j + 1, right))
            elif i is not None and left:
                rows.append(RowDiff(sheet, "-", i + 1, left))
    return Compared(
        Way.CELLS,
        added=added,
        removed=removed,
        cells=cells[:MAX_CELLS],
        rows=rows[:MAX_ROWS],
        truncated=cut or cut_too or len(cells) > MAX_CELLS or len(rows) > MAX_ROWS,
        format_only=office and not cells and not rows and before.keys() == after.keys(),
    )


def _changed_cells(sheet: str, row: int, old: _Row, new: _Row) -> list[CellDiff]:
    return [
        CellDiff(sheet, f"{get_column_letter(col + 1)}{row + 1}", was, now)
        for col, (was, now) in enumerate(zip_longest(old, new, fillvalue=""))
        if was != now
    ]


_PAGES: dict[FileKind, Callable[[bytes, Limits], list[_Page]]] = {
    FileKind.MARKDOWN: _text,
    FileKind.TEXT: _text,
    FileKind.WORD: _word,
    FileKind.SLIDES: _slides,
}
_GRIDS: dict[FileKind, Callable[[bytes, Limits], tuple[_Grid, bool]]] = {
    FileKind.CSV: _csv,
    FileKind.SHEET: _sheets,
}


def compare(kind: FileKind, old: bytes | None, new: bytes | None, limits: Limits) -> Compared:
    office = not kind.plain and old is not None and new is not None
    before, after = old or b"", new or b""
    try:
        if (pages := _PAGES.get(kind)) is not None:
            return _pages(pages(before, limits), pages(after, limits), office=office)
        if (grid := _GRIDS.get(kind)) is not None:
            return _cells(grid(before, limits), grid(after, limits), office=office)
    except Exception as exc:
        logger.info("比不出 %s 文件的内容，只给大小：%r", kind.value, exc)
    return Compared(Way.SIZE)
