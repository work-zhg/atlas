from __future__ import annotations

import re

from ..content import FileKind

__all__ = ["MarkdownText", "Snippet"]

_FRONT_MATTER = re.compile(r"\A\ufeff?---\r?\n.*?\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_PREFIX = re.compile(
    r"(?:>[ \t]?)*(?:#{1,6}[ \t]+|[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d{1,9}\.[ \t]+)?"
)
_LINK = re.compile(r"!?\[([^\[\]]*)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+\"[^\"]*\")?\)")
_PAIRED = re.compile(r"(\*\*|__|~~|`)(?=\S)(.{1,300}?)(?<=\S)\1")
_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
_FENCES = ("```", "~~~")
_RULE = frozenset(" \t:|-=*_")


class MarkdownText:
    @classmethod
    def plain(cls, text: str) -> str:
        lines = (cls._line(line.strip()) for line in _FRONT_MATTER.sub("", text).splitlines())
        return "\n".join(line for line in lines if line)

    @staticmethod
    def _line(line: str) -> str:
        if line.startswith(_FENCES) or _RULE.issuperset(line):
            return ""
        found = _TAG.sub("", _LINK.sub(r"\1", _PREFIX.sub("", line, count=1)))
        found = _PAIRED.sub(r"\2", found)
        if not line.startswith("|"):
            return found.strip()
        cells = (cell.strip() for cell in found.strip("|").split("|"))
        return " ".join(cell for cell in cells if cell)


class Snippet:
    BEFORE = 30
    LENGTH = 160

    @classmethod
    def around(cls, kind: FileKind, near: str, word: str) -> str:
        shown = MarkdownText.plain(near) if kind is FileKind.MARKDOWN else near
        text = " ".join(shown.split())
        start = max(text.lower().find(word) - cls.BEFORE, 0)
        return text[start : start + cls.LENGTH]
