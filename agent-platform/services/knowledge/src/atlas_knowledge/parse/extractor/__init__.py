from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

import atlas_doctext as doctext

from ...errors import Invalid
from ...i18n import t
from ...ragdoc import Document

__all__ = ["SUPPORTED_EXTENSIONS", "extension_of", "extract"]

_HANDLERS = {
    "pdf": doctext.extract_pdf,
    "docx": doctext.extract_docx,
    "xlsx": doctext.extract_xlsx,
    "csv": doctext.extract_csv,
    "md": doctext.extract_text,
    "markdown": doctext.extract_text,
    "mdx": doctext.extract_text,
    "txt": doctext.extract_text,
    "text": doctext.extract_text,
    "json": doctext.extract_text,
    "yaml": doctext.extract_text,
    "yml": doctext.extract_text,
    "html": doctext.extract_html,
    "htm": doctext.extract_html,
}

SUPPORTED_EXTENSIONS = frozenset(_HANDLERS)


def extension_of(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower().lstrip(".")


def extract(filename: str, data: bytes) -> list[Document]:
    ext = extension_of(filename)
    handler = _HANDLERS.get(ext)
    if handler is None:
        raise Invalid(t("document.badType", ext=ext), supported=sorted(SUPPORTED_EXTENSIONS))
    return [
        Document(page_content=s.text, metadata=_metadata(s, filename))
        for s in handler(data)
        if s.text.strip()
    ]


def _metadata(section: doctext.Section, filename: str) -> dict[str, Any]:
    known = {"page": section.page, "sheet": section.sheet, "source": filename}
    return {k: v for k, v in known.items() if v is not None}
