from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, TypedDict, cast

from ..ragdoc import Document

__all__ = ["Block", "DocIR", "EnhanceStats", "ParseReport", "table_markdown", "table_row_texts"]

BLOCK_TYPES = frozenset(
    {"heading", "paragraph", "list_item", "table", "code", "image", "caption", "text"}
)


class EnhanceStats(TypedDict):
    """入库增强做了多少（segment/enhance.py）。"""

    contextual: int
    table_summaries: int
    failed: int


class ParseReport(TypedDict, total=False):
    """解析质量。各格式给得出的项不同；随文档存成 JSON，控制台标出警告，不卡入库、不卡检索。"""

    parser: str
    pages: int
    two_column_pages: int
    scanned_pages: list[int]
    empty_pages: list[int]
    garbled_ratio: float
    headings: int
    tables: int
    images: int
    header_footer_removed: list[str]
    warnings: list[str]
    enhance: EnhanceStats


@dataclass
class Block:
    type: str
    text: str = ""
    level: int | None = None
    table: dict[str, Any] | None = None
    page: int | None = None
    bbox: list[float] | None = None
    asset: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass
class DocIR:
    blocks: list[Block] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    report: ParseReport = field(default_factory=ParseReport)
    images: dict[str, tuple[bytes, str]] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "version": 1,
            "meta": self.meta,
            "report": self.report,
            "blocks": [
                {k: v for k, v in asdict(b).items() if v not in (None, {}, "")} for b in self.blocks
            ],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> DocIR:
        blocks = [
            Block(
                type=b["type"],
                text=b.get("text", ""),
                level=b.get("level"),
                table=b.get("table"),
                page=b.get("page"),
                bbox=b.get("bbox"),
                asset=b.get("asset"),
                attrs=b.get("attrs") or {},
            )
            for b in data.get("blocks") or []
        ]
        return cls(
            blocks=blocks,
            meta=data.get("meta") or {},
            report=cast(ParseReport, data.get("report") or {}),
        )

    @property
    def is_plain_text(self) -> bool:
        return bool(self.blocks) and all(b.type == "text" for b in self.blocks)

    def plain_text(self) -> str:
        return "\n\n".join(render_block(b) for b in self.blocks if render_block(b))

    def page_documents(self, source: str = "") -> list[Document]:
        pages: dict[int | None, list[str]] = {}
        for b in self.blocks:
            if b.type == "caption" and b.attrs.get("attached"):
                continue
            text = b.text.strip() if b.type == "heading" else render_block(b, table_as_rows=True)
            if text:
                pages.setdefault(b.page, []).append(text)
        out: list[Document] = []
        for page, parts in pages.items():
            meta: dict[str, Any] = {"source": source}
            if page is not None:
                meta["page"] = page
            out.append(Document(page_content="\n\n".join(parts), metadata=meta))
        return out


def table_markdown(rows: list[list[str]], header_rows: int = 1) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    head = norm[0] if header_rows else [f"列{i + 1}" for i in range(width)]
    body = norm[1:] if header_rows else norm
    lines = ["| " + " | ".join(head) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(lines)


def table_row_texts(rows: list[list[str]], header_rows: int = 1) -> list[str]:
    if not rows:
        return []
    width = max(len(r) for r in rows)
    header = (
        [_cell(h) or f"列{i + 1}" for i, h in enumerate(rows[0] + [""] * (width - len(rows[0])))]
        if header_rows
        else [f"列{i + 1}" for i in range(width)]
    )
    out = []
    for r in rows[1:] if header_rows else rows:
        pairs = [f'"{h}":"{_cell(v)}"' for h, v in zip(header, r, strict=False) if _cell(v)]
        if pairs:
            out.append(";".join(pairs))
    return out


def render_block(b: Block, *, table_as_rows: bool = False) -> str:
    if b.type == "table" and b.table:
        rows, hr = b.table.get("rows") or [], int(b.table.get("header_rows", 1))
        return "\n".join(table_row_texts(rows, hr)) if table_as_rows else table_markdown(rows, hr)
    if b.type == "heading":
        return f"{'#' * max(1, min(b.level or 1, 6))} {b.text}"
    if b.type == "image":
        return image_text(b)
    if b.type == "code":
        return f"```\n{b.text}\n```"
    return b.text.strip()


def image_text(b: Block) -> str:
    caption = (b.attrs.get("caption") or "").strip() or "图片"
    return f"![{caption}](kb-asset:{b.asset})" if b.asset else f"[{caption}]"


def _cell(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split()).replace("|", "\\|")
