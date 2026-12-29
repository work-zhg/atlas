from __future__ import annotations

import re

__all__ = ["repo_name"]

_WORD = re.compile(r"[a-z0-9]+")
_MAX = 50


def repo_name(title: str) -> str:
    import jieba
    from pypinyin import lazy_pinyin

    parts: list[str] = []
    for word in jieba.cut(title.strip()):
        spelled = "".join(lazy_pinyin(word)).lower()
        parts += _WORD.findall(spelled)
    return "-".join(parts)[:_MAX].strip("-") or "wiki"
