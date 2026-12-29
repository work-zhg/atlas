from __future__ import annotations

from collections.abc import Callable

from ..errors import Invalid
from ..i18n import t
from . import office, pdf_layout, tabular, text
from .docir import Block, DocIR
from .extractor import SUPPORTED_EXTENSIONS as _LEGACY
from .extractor import extension_of, extract
from .navigation import navigation_warning

__all__ = ["PARSER_OPTIONS", "SUPPORTED_EXTENSIONS", "DocumentParser", "ParserRouter"]

PARSER_OPTIONS = ("auto", "text")

DocumentParser = Callable[[bytes, str], DocIR]

_PARSERS: dict[str, DocumentParser] = {
    "pdf": pdf_layout.PdfLayoutParser.parse,
    "docx": office.OfficeParser.docx,
    "pptx": office.OfficeParser.pptx,
    "xlsx": tabular.TabularParser.xlsx,
    "csv": tabular.TabularParser.csv,
    "html": text.TextParser.html,
    "htm": text.TextParser.html,
    "md": text.TextParser.markdown,
    "markdown": text.TextParser.markdown,
    "mdx": text.TextParser.markdown,
}
for _ext in _LEGACY:
    _PARSERS.setdefault(_ext, text.TextParser.text)

SUPPORTED_EXTENSIONS = frozenset(_PARSERS)


class PlainTextParser:
    @staticmethod
    def parse(data: bytes, filename: str) -> DocIR:
        blocks = [
            Block(type="text", text=d.page_content, page=d.metadata.get("page"))
            for d in extract(filename, data)
            if d.page_content.strip()
        ]
        return DocIR(blocks=blocks, meta={"parser": "text"}, report={"parser": "text"})


class ParserRouter:
    @staticmethod
    def parse(filename: str, data: bytes, parser: str = "auto") -> DocIR:
        ext = extension_of(filename)
        impl = _PARSERS.get(ext)
        if impl is None:
            raise Invalid(t("document.badType", ext=ext), supported=sorted(SUPPORTED_EXTENSIONS))
        if parser == "text" and ext in _LEGACY:
            impl = PlainTextParser.parse
        ir = impl(data, filename)
        ir.meta.setdefault("source", filename)
        ir.meta.setdefault("format", ext)
        nav = navigation_warning("\n".join(b.text for b in ir.blocks if b.text))
        if nav:
            ir.report = {**ir.report, "warnings": [*ir.report.get("warnings", []), nav]}
        return ir
