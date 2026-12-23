"""纯文本类格式（txt / md / json / yaml / html）：整段原文一个 text 块。

它们没有页码与坐标可保留；结构（Markdown 标题、中文编号标题、表格、代码块）交给现有的
文本结构识别（segment/structure.py StructureChunker），行为与原解析器完全一致。

Markdown 多做两件事（分段与检索评估 2026-12-15）：
    frontmatter   开头的 `---…---`（YAML）不进正文：title 作文档标题（进向量化前缀，原先退回
                  英文文件名），description 作为正文的第一段（作者写的摘要）；其余字段丢掉
    HTML 注释     `<!-- … -->` 渲染时看不见（markdownlint 开关、VuePress 的 @include 指令），
                  去掉；代码块里的原样保留
"""

from __future__ import annotations

import re

from .docir import Block, DocIR
from .extractor.builtin import decode_text, extract_html

__all__ = ["TextParser"]

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
#: frontmatter 里只取这两个顶层字段（单行字符串）；不引入 YAML 库
_FIELD = re.compile(r"^(title|description)[ \t]*:[ \t]*(.*?)[ \t]*$", re.M)
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_COMMENT = re.compile(r"<!--.*?-->", re.S)


class TextParser:
    """文本类：整段原文一个 text 块，结构交给分段的文本结构识别。"""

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
    """去掉代码块以外的 HTML 注释（留下的空行无妨：清洗时连续空行会并成一个）。"""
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
