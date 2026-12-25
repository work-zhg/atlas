from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..parse.headings import FENCE, detect_cn_levels, split_article
from ..ragdoc import path_text
from .splitter import RecursiveSplitter

__all__ = ["Embed", "Parent", "Section", "StructureChunker", "StructureOptions", "Unit"]

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+•]|\d{1,3}[.)、])\s+")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")

_CN_BASE = 10

Embed = Callable[[list[str]], list[list[float]]]

_SEMANTIC_PERCENTILE = 0.2
_SEMANTIC_MIN_FILL = 0.4


@dataclass
class StructureOptions:
    max_heading_level: int = 3
    max_length: int = 3000
    min_length: int = 0
    child_max_length: int = 300
    child_min_length: int = 20
    embed: Embed | None = None


@dataclass
class Unit:
    kind: str
    text: str
    gap: bool = False
    table_header: str = ""
    page: int | None = None
    bbox: list[float] | None = None
    asset: str | None = None
    group: str | None = None
    inline: bool = False


@dataclass
class Section:
    path: list[str]
    heading: str | None
    units: list[Unit] = field(default_factory=list)

    @property
    def parent_path(self) -> list[str]:
        return self.path[:-1] if self.heading is not None else self.path


@dataclass
class Parent:
    path: list[str]
    content: str
    units: list[Unit]
    unit_paths: list[list[str]]

    def locator(self) -> dict[str, object] | None:
        pages: list[int] = []
        boxes: list[dict[str, object]] = []
        assets: list[str] = []
        for u in self.units:
            if u.page is not None and u.page not in pages:
                pages.append(u.page)
            if u.bbox is not None:
                box: dict[str, object] = {"page": u.page, "bbox": u.bbox}
                if not boxes or boxes[-1] != box:
                    boxes.append(box)
            if u.asset and u.asset not in assets:
                assets.append(u.asset)
        if not pages and not boxes and not assets:
            return None
        out: dict[str, object] = {"pages": sorted(pages)}
        if boxes:
            out["boxes"] = boxes
        if assets:
            out["assets"] = assets
        return out


def _strip_md(title: str) -> str:
    title = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), title)
    title = re.sub(r"`([^`]+)`", r"\1", title)
    title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", title)
    return title.strip()


def _block_article(text: str) -> tuple[str, str, str] | None:
    first, nl, rest = text.partition("\n")
    art = split_article(first)
    return (art[0], art[1], art[2] + nl + rest) if art else None


def _cn_title(line: str) -> str:
    art = split_article(line)
    return art[0] if art else _strip_md(line)


def _heading_ranks(levels: dict[int, int]) -> dict[int, int]:
    order = sorted(set(levels.values()))
    rank = {lv: i + 1 for i, lv in enumerate(order)}
    return {i: rank[lv] for i, lv in levels.items()}


class StructureChunker:
    @staticmethod
    def sections(text: str, max_heading_level: int = 3) -> list[Section]:
        lines = text.split("\n")

        levels: dict[int, int] = {}
        titles: dict[int, str] = {}
        in_code = False
        for i, raw in enumerate(lines):
            if FENCE.match(raw):
                in_code = not in_code
                continue
            if not in_code and (m := _MD_HEADING.match(raw)):
                levels[i] = len(m.group(1))
                titles[i] = _strip_md(m.group(2))
        md = set(levels)
        if len(set(levels.values())) < max_heading_level:
            for i, lv in detect_cn_levels(lines, skip=md).items():
                levels[i] = _CN_BASE + lv
                titles[i] = _cn_title(lines[i].strip())
        ranks = _heading_ranks(levels)

        sections: list[Section] = []
        stack: list[tuple[int, str]] = []
        current = Section(path=[], heading=None)
        sections.append(current)

        unit: Unit | None = None
        gap = False
        i = 0

        def close() -> None:
            nonlocal unit
            if unit is not None and unit.text.strip():
                current.units.append(unit)
            unit = None

        while i < len(lines):
            raw = lines[i]
            line = raw.rstrip()

            if FENCE.match(line):
                close()
                fence = FENCE.match(line).group(1)  # type: ignore[union-attr]
                block = [line]
                i += 1
                while i < len(lines):
                    block.append(lines[i].rstrip())
                    if lines[i].strip().startswith(fence):
                        i += 1
                        break
                    i += 1
                current.units.append(Unit("code", "\n".join(block), gap))
                gap = False
                continue

            if i in ranks:
                close()
                rank = ranks[i]
                if rank <= max_heading_level:
                    while stack and stack[-1][0] >= rank:
                        stack.pop()
                    stack.append((rank, titles[i]))
                    art = None if i in md else split_article(line.strip())
                    current = Section(
                        path=[t for _, t in stack], heading=art[1] if art else line.strip()
                    )
                    sections.append(current)
                    if art:
                        current.units.append(Unit("paragraph", art[2], inline=True))
                else:
                    current.units.append(Unit("heading", line.strip(), gap))
                gap = False
                i += 1
                continue

            stripped = line.strip()
            if not stripped:
                close()
                gap = True
                i += 1
                continue
            if _RULE.match(stripped):
                close()
                gap = True
                i += 1
                continue

            if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
                close()
                header = stripped
                rows: list[str] = []
                j = i + 2
                while j < len(lines) and lines[j].strip().startswith("|"):
                    rows.append(lines[j].strip())
                    j += 1
                current.units.append(Unit("table_head", f"{header}\n{lines[i + 1].strip()}", gap))
                current.units.extend(Unit("table_row", r, False, header) for r in rows)
                gap = False
                i = j
                continue

            if _LIST_ITEM.match(line):
                close()
                unit = Unit("list_item", line, gap)
            elif unit is None:
                unit = Unit("paragraph", line, gap)
            else:
                unit.text = f"{unit.text}\n{line}"
            gap = False
            i += 1
        close()

        return [s for s in sections if s.units]

    @staticmethod
    def sections_of_blocks(blocks: list, max_heading_level: int = 3) -> list[Section]:
        from ..parse.docir import image_text, table_markdown

        levels: dict[int, int] = {
            i: b.level or 1 for i, b in enumerate(blocks) if b.type == "heading"
        }
        if len(set(levels.values())) < max_heading_level:
            cand = {
                i: b.text.strip().partition("\n")[0]
                for i, b in enumerate(blocks)
                if b.type == "paragraph"
                and ("\n" not in b.text.strip() or _block_article(b.text.strip()))
            }
            idx = list(cand)
            found = detect_cn_levels([cand[i] for i in idx])
            levels.update({idx[k]: _CN_BASE + lv for k, lv in found.items()})
        ranks = _heading_ranks(levels)

        sections: list[Section] = []
        stack: list[tuple[int, str]] = []
        current = Section(path=[], heading=None)
        sections.append(current)
        table_no = 0

        for i, b in enumerate(blocks):
            if b.type == "text":
                for sec in StructureChunker.sections(b.text, max_heading_level):
                    if sec.heading is None and not sec.path:
                        current.units.extend(sec.units)
                    else:
                        sec.path = [t for _, t in stack] + sec.path
                        sections.append(sec)
                        current = sec
                continue
            if i in ranks:
                art = _block_article(b.text.strip()) if b.type == "paragraph" else None
                title = art[0] if art else _strip_md(b.text.strip())
                if ranks[i] <= max_heading_level:
                    while stack and stack[-1][0] >= ranks[i]:
                        stack.pop()
                    stack.append((ranks[i], title))
                    current = Section(path=[t for _, t in stack], heading=art[1] if art else title)
                    sections.append(current)
                    if art:
                        current.units.append(
                            Unit("paragraph", art[2], page=b.page, bbox=b.bbox, inline=True)
                        )
                elif art:
                    current.units.append(
                        Unit("paragraph", b.text.strip(), True, page=b.page, bbox=b.bbox)
                    )
                else:
                    current.units.append(Unit("heading", title, True, page=b.page, bbox=b.bbox))
                continue
            loc = {"page": b.page, "bbox": b.bbox}
            if b.type == "table" and b.table:
                table_no += 1
                md = table_markdown(b.table.get("rows") or [], int(b.table.get("header_rows", 1)))
                lines = md.split("\n")
                group = f"t{table_no}"
                current.units.append(
                    Unit("table_head", "\n".join(lines[:2]), True, group=group, **loc)
                )
                current.units.extend(
                    Unit("table_row", row, False, lines[0], group=group, **loc) for row in lines[2:]
                )
            elif b.type == "image":
                current.units.append(Unit("image", image_text(b), True, asset=b.asset, **loc))
            elif b.type == "caption" and b.attrs.get("attached"):
                continue
            elif b.type == "code":
                current.units.append(Unit("code", f"```\n{b.text}\n```", True, **loc))
            elif b.text.strip():
                kind = "list_item" if b.type == "list_item" else "paragraph"
                current.units.append(Unit(kind, b.text.strip(), kind == "paragraph", **loc))

        return [s for s in sections if s.units]

    @staticmethod
    def parents(sections: list[Section], opts: StructureOptions) -> list[Parent]:
        parents: list[Parent] = []
        prev_whole: tuple[list[str], Section] | None = None
        for sec in sections:
            packed = _pack_section(sec, opts.max_length, opts.embed)
            whole = len(packed) == 1
            if (
                whole
                and prev_whole is not None
                and opts.min_length > 0
                and parents
                and prev_whole[0] == sec.parent_path
                and len(parents[-1].content) < opts.min_length
                and len(packed[0].content) < opts.min_length
                and len(parents[-1].content) + 2 + len(packed[0].content) <= opts.max_length
            ):
                last = parents[-1]
                merged_units = [*last.units, *packed[0].units]
                parents[-1] = Parent(
                    path=sec.parent_path,
                    content=f"{last.content}\n\n{packed[0].content}",
                    units=merged_units,
                    unit_paths=[*last.unit_paths, *packed[0].unit_paths],
                )
                prev_whole = (sec.parent_path, sec)
                continue
            parents.extend(packed)
            prev_whole = (sec.parent_path, sec) if whole else None
        return parents

    @staticmethod
    def children(parent: Parent, opts: StructureOptions) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        pending: list[Unit] = []
        pending_path: list[str] = []

        def size(units: list[Unit]) -> int:
            return len("\n".join(x.text for x in units))

        def emit(units: list[Unit], path: list[str]) -> None:
            text = "\n".join(u.text for u in units).strip()
            if not text:
                return
            header = next((u.table_header for u in units if u.table_header), "")
            context = "\n".join(p for p in (path_text(path), header) if p)
            for piece in _split_oversized(Unit("paragraph", text), opts.child_max_length):
                out.append((piece.text, context))

        for u, path in zip(parent.units, parent.unit_paths, strict=True):
            if u.kind == "table_head":
                continue
            if pending and (
                path != pending_path
                or u.table_header != pending[-1].table_header
                or (not u.table_header and size([*pending, u]) > opts.child_max_length)
            ):
                emit(pending, pending_path)
                pending = []
            pending.append(u)
            pending_path = path
            if u.table_header and size(pending) >= opts.child_min_length:
                emit(pending, pending_path)
                pending = []
        if pending:
            if (
                out
                and size(pending) < opts.child_min_length
                and pending_path == (parent.unit_paths[-1] if parent.unit_paths else [])
            ):
                text, ctx = out[-1]
                out[-1] = (f"{text}\n" + "\n".join(x.text for x in pending), ctx)
            else:
                emit(pending, pending_path)
        return out


def _join_units(units: list[Unit], heading: str | None = None) -> str:
    parts: list[str] = []
    if heading:
        parts.append(heading)
    for u in units:
        if parts:
            parts.append("" if u.inline else "\n\n" if u.gap else "\n")
        parts.append(u.text)
    return "".join(parts).strip()


def _split_oversized(u: Unit, limit: int) -> list[Unit]:
    if len(u.text) <= limit:
        return [u]
    pieces = _pack(
        RecursiveSplitter(chunk_size=limit, chunk_overlap=0, fixed_separator="\n").split_text(
            u.text
        ),
        limit,
    )
    out = [
        Unit(
            u.kind,
            p.strip(),
            u.gap if k == 0 else False,
            u.table_header,
            page=u.page,
            bbox=u.bbox,
            asset=u.asset,
            group=u.group,
        )
        for k, p in enumerate(pieces)
        if p.strip()
    ]
    return out or [u]


def _pack(pieces: list[str], limit: int) -> list[str]:
    out: list[str] = []
    for p in pieces:
        if not p.strip():
            continue
        if out and len(out[-1]) + 1 + len(p) <= limit:
            out[-1] = f"{out[-1]}\n{p}"
        else:
            out.append(p)
    return out


def _semantic_breaks(units: list[Unit], embed: Embed) -> set[int]:
    import numpy as np

    idx = [k for k, u in enumerate(units) if u.kind in ("paragraph", "list_item", "heading")]
    if len(idx) < 4:
        return set()
    vecs = np.asarray(embed([units[k].text[:512] for k in idx]), dtype=np.float64)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12
    sims = (vecs[1:] * vecs[:-1]).sum(axis=1)
    cut = float(np.quantile(sims, _SEMANTIC_PERCENTILE))
    return {idx[j + 1] for j, s in enumerate(sims) if s <= cut}


def _pack_section(section: Section, max_length: int, embed: Embed | None = None) -> list[Parent]:
    head = section.heading
    budget = max_length - (len(head) + 1 if head else 0)
    units: list[Unit] = []
    for u in section.units:
        units.extend(_split_oversized(u, max(budget, 50)))
    total = sum(len(u.text) + 1 for u in units) + (len(head) if head else 0)
    breaks = _semantic_breaks(units, embed) if embed is not None and total > max_length else set()

    group_size: dict[str, int] = {}
    for u in units:
        if u.group:
            group_size[u.group] = group_size.get(u.group, 0) + len(u.text) + 1

    parents: list[Parent] = []
    window: list[Unit] = []
    size = len(head) if head else 0
    first = True
    for k, u in enumerate(units):
        extra = len(u.text) + (2 if u.gap else 1)
        starts_group = u.group is not None and (k == 0 or units[k - 1].group != u.group)
        need = group_size[u.group] if starts_group and u.group else extra
        if starts_group and need > max_length:
            need = extra
        semantic_cut = k in breaks and size >= max_length * _SEMANTIC_MIN_FILL
        if window and (size + need > max_length or semantic_cut):
            parents.append(
                Parent(
                    section.path,
                    _join_units(window, head if first else None),
                    window,
                    [section.path] * len(window),
                )
            )
            first = False
            window, size = [], 0
        window.append(u)
        size += extra
    if window:
        parents.append(
            Parent(
                section.path,
                _join_units(window, head if first else None),
                window,
                [section.path] * len(window),
            )
        )
    return parents
