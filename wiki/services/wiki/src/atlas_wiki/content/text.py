from __future__ import annotations

import logging
from collections.abc import Callable

import atlas_doctext as doctext

from .kinds import FileKind, extension_of

__all__ = ["TextExtractor"]

logger = logging.getLogger(__name__)


def _pages(sections: list[doctext.Section]) -> str:
    parts = [f"{s.sheet}\n{s.text}" if s.sheet else s.text for s in sections]
    return "\n\n".join(p for p in parts if p.strip())


_READERS: dict[FileKind, Callable[[bytes], list[doctext.Section]]] = {
    FileKind.WORD: doctext.extract_docx,
    FileKind.SLIDES: doctext.extract_pptx,
    FileKind.SHEET: doctext.extract_xlsx,
    FileKind.PDF: doctext.extract_pdf,
}


class TextExtractor:
    @staticmethod
    def readable(kind: FileKind) -> bool:
        return kind.plain or kind in _READERS

    @staticmethod
    def extract(kind: FileKind, path: str, data: bytes) -> str:
        if kind.plain:
            return doctext.decode_text(data).replace("\x00", "")
        reader = _READERS.get(kind)
        if reader is None:
            return ""
        try:
            return _pages(reader(data)).replace("\x00", "")
        except Exception as exc:
            logger.info("提取不了 .%s 文件的文字：%r", extension_of(path), exc)
            return ""
