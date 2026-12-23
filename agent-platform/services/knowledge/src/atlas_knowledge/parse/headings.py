"""按中文编号识别标题（第 X 章 / 第 X 条 / 一、……），规则组借鉴 RAGFlow 手册模板。

PDF 解析和结构感知分段都用它：分段依赖解析，不反过来。
"""

from __future__ import annotations

import re
from collections.abc import Container

__all__ = ["FENCE", "detect_cn_levels", "split_article"]

#: 代码块的围栏：围栏里的行不当标题
FENCE = re.compile(r"^\s*(```|~~~)")

_CN_NUM = "零一二三四五六七八九十百千0-9"
#: 中文编号标题的规则组（RAGFlow 手册模板同款思路）：每组按层级从高到低排列，
#: 选匹配行最多的一组。只对「短、不以句末标点结尾」的行生效，避免把正文当标题。
_CN_FAMILIES: list[list[re.Pattern[str]]] = [
    [
        re.compile(rf"^第[{_CN_NUM}]+(?:编|部分)"),
        re.compile(rf"^第[{_CN_NUM}]+章"),
        re.compile(rf"^第[{_CN_NUM}]+节"),
        re.compile(rf"^第[{_CN_NUM}]+条"),
    ],
    [
        re.compile(rf"^第[{_CN_NUM}]+章"),
        re.compile(rf"^第[{_CN_NUM}]+节"),
        re.compile(r"^[零一二三四五六七八九十百]+、"),
        re.compile(r"^[（(][零一二三四五六七八九十百]+[)）]"),
    ],
    [
        re.compile(r"^[零一二三四五六七八九十百]+、"),
        re.compile(r"^[（(][零一二三四五六七八九十百]+[)）]"),
        re.compile(r"^\d{1,2}\.\d{1,2}(?:\s|$|[^\d.])"),
        re.compile(r"^\d{1,2}\.\d{1,2}\.\d{1,2}(?:\s|$|[^\d.])"),
    ],
]
_CN_HEADING_MAX_LEN = 50
_SENTENCE_END = tuple("。；;，,：:！!？?")
#: 条号和正文在同一行：「第三条　职工……」「第三条【试用期】劳动合同……」
_ARTICLE = re.compile(rf"^(第[{_CN_NUM}]+条)(?=[\s【\[]|$)(\s*[【\[][^】\]\n]{{1,30}}[】\]])?\s*")


def _short_heading(line: str) -> bool:
    return len(line) <= _CN_HEADING_MAX_LEN and not line.endswith(_SENTENCE_END)


def split_article(line: str) -> tuple[str, str, str] | None:
    """条号和正文在同一行 → (路径里的标题, 标题部分原文, 正文)；不是这样的行返回 None。

    ★ 短、不以句末标点结尾的（「第三条　适用范围」）是带条旨的标题，整行是标题，不拆。
    """
    m = _ARTICLE.match(line)
    if not m or m.end() >= len(line) or _short_heading(line):
        return None
    return m.group(1) + (m.group(2) or "").strip(), line[: m.end()], line[m.end() :]


def detect_cn_levels(lines: list[str], skip: Container[int] = ()) -> dict[int, int]:
    """按中文编号规则组识别标题：行号 → 规则组内的层级（0 起）。skip：已经是标题的行。"""
    best: dict[int, int] = {}
    in_code = False
    candidates: list[tuple[int, str]] = []
    for i, raw in enumerate(lines):
        if FENCE.match(raw):
            in_code = not in_code
            continue
        line = raw.strip()
        if in_code or not line or i in skip or line.startswith("|"):
            continue
        # 短、不以句末标点结尾的行才可能是标题；条号和正文在同一行的条款除外
        if not _short_heading(line) and not split_article(line):
            continue
        candidates.append((i, line))
    for family in _CN_FAMILIES:
        found: dict[int, int] = {}
        for i, line in candidates:
            for level, pat in enumerate(family):
                if pat.match(line):
                    found[i] = level
                    break
        if len(found) > len(best):
            best = found
    return best if len(best) >= 2 else {}
