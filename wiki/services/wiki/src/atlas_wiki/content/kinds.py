from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath

__all__ = ["FileKind", "extension_of", "kind_of", "media_type"]


class FileKind(StrEnum):
    MARKDOWN = "markdown"
    CSV = "csv"
    TEXT = "text"
    WORD = "word"
    SLIDES = "slides"
    SHEET = "sheet"
    OLD_OFFICE = "old_office"
    PDF = "pdf"
    IMAGE = "image"
    OTHER = "other"

    @property
    def plain(self) -> bool:
        return self in (FileKind.MARKDOWN, FileKind.CSV, FileKind.TEXT)

    @property
    def office(self) -> bool:
        return self in (FileKind.WORD, FileKind.SLIDES, FileKind.OLD_OFFICE)

    @property
    def agent_editable(self) -> bool:
        return self.plain or self in (FileKind.WORD, FileKind.SLIDES, FileKind.SHEET)


_IMAGES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "svg": "image/svg+xml",
}
_TEXTS = (
    "txt text log json jsonl yaml yml toml ini conf cfg properties env xml html htm css scss less "
    "js jsx ts tsx mjs cjs vue py java kt go rs c h cc cpp hpp cs rb php swift sql sh bash zsh bat "
    "ps1 lua r scala dart proto graphql tf gradle dockerfile makefile gitignore gitattributes rst "
    "tex srt vtt"
)
_KINDS = {
    **dict.fromkeys(("md", "markdown", "mdx"), FileKind.MARKDOWN),
    **dict.fromkeys(("csv", "tsv"), FileKind.CSV),
    **dict.fromkeys(_TEXTS.split(), FileKind.TEXT),
    "docx": FileKind.WORD,
    "pptx": FileKind.SLIDES,
    "xlsx": FileKind.SHEET,
    **dict.fromkeys(("doc", "xls", "ppt"), FileKind.OLD_OFFICE),
    "pdf": FileKind.PDF,
    **dict.fromkeys(_IMAGES, FileKind.IMAGE),
}


def extension_of(path: str) -> str:
    file = PurePosixPath(path)
    return (file.suffix or file.name).lower().lstrip(".")


def kind_of(path: str) -> FileKind:
    return _KINDS.get(extension_of(path), FileKind.OTHER)


def media_type(path: str) -> str | None:
    if kind_of(path) is FileKind.PDF:
        return "application/pdf"
    return _IMAGES.get(extension_of(path))
