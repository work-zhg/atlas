from __future__ import annotations

import re

__all__ = ["chinese_pct"]

UNSURE = 50

_CHINESE = re.compile(r"[\u4e00-\u9fff]")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_CODE = re.compile(r"```.*?```|`[^`]*`", re.S)


def chinese_pct(text: str) -> int:
    said = _CODE.sub(" ", text)
    chinese, words = len(_CHINESE.findall(said)), len(_WORD.findall(said))
    return round(100 * chinese / (chinese + words)) if chinese + words else UNSURE
