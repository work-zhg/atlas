from __future__ import annotations

import re
from collections.abc import Container

__all__ = ["FENCE", "detect_cn_levels", "split_article"]

FENCE = re.compile(r"^\s*(```|~~~)")

_CN_NUM = "零一二三四五六七八九十百千0-9"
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
_ARTICLE = re.compile(rf"^(第[{_CN_NUM}]+条)(?=[\s【\[]|$)(\s*[【\[][^】\]\n]{{1,30}}[】\]])?\s*")


def _short_heading(line: str) -> bool:
    return len(line) <= _CN_HEADING_MAX_LEN and not line.endswith(_SENTENCE_END)


def split_article(line: str) -> tuple[str, str, str] | None:
    m = _ARTICLE.match(line)
    if not m or m.end() >= len(line) or _short_heading(line):
        return None
    return m.group(1) + (m.group(2) or "").strip(), line[: m.end()], line[m.end() :]


def detect_cn_levels(lines: list[str], skip: Container[int] = ()) -> dict[int, int]:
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
