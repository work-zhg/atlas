from __future__ import annotations

import re

from .docir import Block, DocIR
from .extractor.builtin import decode_text, extract_html

__all__ = ["TextParser"]

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_FIELD = re.compile(r"^(title|description)[ \t]*:[ \t]*(.*?)[ \t]*$", re.M)
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_COMMENT = re.compile(r"<!--.*?-->", re.S)


class TextParser:
    @staticmethod
    def text(data: bytes, filename: str = "") -> DocIR:
        return DocIR(blocks=[Block(type="text", text=decode_text(data))], meta={"parser": "text"})

    @staticmethod
    def markdown(data: bytes, filename: str = "") -> DocIR:
        text = decode_text(data)
        meta: dict[str, str] = {"parser": "markdown"}
        m = _FRONTMATTER.match(text)
        if m:
            fields = {k: _unquote(v) for k, v in _FIELD.findall(m.group(1))}
            text = text[m.end() :]
            if fields.get("title"):
                meta["title"] = fields["title"]
            if fields.get("description"):
                text = f"{fields['description']}\n\n{text}"
        return DocIR(blocks=[Block(type="text", text=_strip_comments(text))], meta=meta)

    @staticmethod
    def html(data: bytes, filename: str = "") -> DocIR:
        docs = extract_html(data)
        text = "\n\n".join(d.page_content for d in docs)
        return DocIR(blocks=[Block(type="text", text=text)], meta={"parser": "html"})


def _unquote(v: str) -> str:
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1].strip()
    return v


def _strip_comments(text: str) -> str:
    out: list[str] = []
    chunk: list[str] = []
    fenced = False

    def flush() -> None:
        if chunk:
            out.extend(_COMMENT.sub("", "\n".join(chunk)).split("\n"))
            chunk.clear()

    for line in text.split("\n"):
        if _FENCE.match(line):
            if not fenced:
                flush()
            fenced = not fenced
            out.append(line)
        elif fenced:
            out.append(line)
        else:
            chunk.append(line)
    flush()
    return "\n".join(out)
