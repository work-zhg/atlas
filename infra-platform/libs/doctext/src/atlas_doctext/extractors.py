from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

__all__ = [
    "Section",
    "decode_text",
    "extract_csv",
    "extract_docx",
    "extract_html",
    "extract_pdf",
    "extract_pptx",
    "extract_text",
    "extract_xlsx",
]


@dataclass(frozen=True)
class Section:
    text: str
    page: int | None = None
    sheet: str | None = None


def decode_text(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        return str(best) if best is not None else data.decode("utf-8", errors="replace")


def extract_text(data: bytes) -> list[Section]:
    return [Section(decode_text(data))]


def extract_pdf(data: bytes) -> list[Section]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    docs: list[Section] = []
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            textpage = page.get_textpage()
            try:
                text = textpage.get_text_range()
            finally:
                textpage.close()
                page.close()
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            docs.append(Section(text, page=index + 1))
    finally:
        pdf.close()
    return docs


def _md_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [[c.replace("|", "\\|").replace("\n", " ").strip() for c in r] for r in rows]
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def extract_docx(data: bytes) -> list[Section]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(io.BytesIO(data))
    parts: list[str] = []
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, document)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name or "") if para.style is not None else ""
            if style.startswith("Heading"):
                level = style.removeprefix("Heading").strip()
                hashes = "#" * (int(level) if level.isdigit() else 1)
                text = f"{hashes} {text}"
            parts.append(text)
        elif tag == "tbl":
            table = Table(child, document)
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            if rows:
                parts.append(_md_table(rows))
    return [Section("\n\n".join(parts))]


def _slide_texts(shapes: Iterable[Any]) -> Iterator[str]:
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _slide_texts(shape.shapes)
        elif shape.has_text_frame:
            yield shape.text_frame.text.strip()
        elif getattr(shape, "has_table", False):
            yield _md_table([[c.text for c in row.cells] for row in shape.table.rows])


def extract_pptx(data: bytes) -> list[Section]:
    from pptx import Presentation

    sections: list[Section] = []
    for number, slide in enumerate(Presentation(io.BytesIO(data)).slides, start=1):
        texts = [t for t in _slide_texts(slide.shapes) if t]
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            texts += [f"备注：{notes}"] if notes else []
        if texts:
            sections.append(Section("\n".join(texts), page=number))
    return sections


def _row_text(header: list[str], row: list[object]) -> str:
    pairs = []
    for key, value in zip(header, row, strict=False):
        if value is None or str(value).strip() == "":
            continue
        pairs.append(f'"{key}":"{str(value).strip()}"')
    return ";".join(pairs)


def extract_xlsx(data: bytes) -> list[Section]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    docs: list[Section] = []
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            header_row = next(rows, None)
            if header_row is None:
                continue
            header = [
                str(h).strip() if h is not None else f"列{i + 1}" for i, h in enumerate(header_row)
            ]
            lines = [t for r in rows if (t := _row_text(header, list(r)))]
            if lines:
                docs.append(Section("\n".join(lines), sheet=ws.title))
    finally:
        wb.close()
    return docs


def extract_csv(data: bytes) -> list[Section]:
    reader = csv.reader(io.StringIO(decode_text(data)))
    header = next(reader, None)
    if not header:
        return []
    header = [h.strip() or f"列{i + 1}" for i, h in enumerate(header)]
    lines = [t for r in reader if (t := _row_text(header, list(r)))]
    return [Section("\n".join(lines))]


_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "main",
    "header",
    "footer",
    "aside",
    "blockquote",
    "dd",
    "dt",
    "figure",
    "figcaption",
}


def _html_inline(node: Any) -> str:
    from bs4 import NavigableString

    if isinstance(node, NavigableString):
        return str(node)
    if node.name == "br":
        return "\n"
    return "".join(_html_inline(c) for c in node.children)


def _html_blocks(node: Any, out: list[str]) -> None:
    from bs4 import NavigableString

    for child in node.children:
        if isinstance(child, NavigableString):
            text = str(child).strip()
            if text:
                out.append(text)
            continue
        name = child.name
        if name in {"script", "style", "noscript", "template", "nav"}:
            continue
        if name and len(name) == 2 and name[0] == "h" and name[1] in "123456":
            text = " ".join(_html_inline(child).split())
            if text:
                out.append(f"{'#' * int(name[1])} {text}")
        elif name in {"ul", "ol"}:
            items = []
            for k, li in enumerate(child.find_all("li", recursive=False), start=1):
                text = " ".join(_html_inline(li).split())
                if text:
                    items.append(f"{k}. {text}" if name == "ol" else f"- {text}")
            if items:
                out.append("\n".join(items))
        elif name == "table":
            rows = [
                [" ".join(_html_inline(c).split()) for c in tr.find_all(["th", "td"])]
                for tr in child.find_all("tr")
            ]
            rows = [r for r in rows if any(r)]
            if rows:
                out.append(_md_table(rows))
        elif name == "pre":
            out.append(f"```\n{child.get_text().rstrip()}\n```")
        elif name in _BLOCK_TAGS or name in {"body", "html"}:
            if child.find(
                [
                    "p",
                    "div",
                    "h1",
                    "h2",
                    "h3",
                    "h4",
                    "h5",
                    "h6",
                    "ul",
                    "ol",
                    "table",
                    "pre",
                    "section",
                ]
            ):
                _html_blocks(child, out)
            else:
                text = "\n".join(
                    line.strip() for line in _html_inline(child).splitlines() if line.strip()
                )
                if text:
                    out.append(text)
        else:
            text = " ".join(_html_inline(child).split())
            if text:
                out.append(text)


def extract_html(data: bytes) -> list[Section]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(decode_text(data), "html.parser")
    root = soup.body or soup
    blocks: list[str] = []
    _html_blocks(root, blocks)
    return [Section("\n\n".join(blocks))]
