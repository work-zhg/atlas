from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

__all__ = ["KeywordIndex", "terms_of"]

_WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
# fmt: off
_COMMON = frozenset({
    "一个", "一下", "一些", "一点", "什么", "怎么", "可以", "帮我", "给我", "告诉", "这个", "那个",
    "这段", "我的", "你的", "他的", "我要", "我想", "需要", "进行", "使用", "用来", "用于", "以及",
    "或者", "如果", "时候", "现在", "所有",
    "a", "an", "and", "are", "can", "for", "from", "help", "in", "is", "it", "me", "my", "of",
    "on", "please", "that", "the", "this", "to", "was", "with", "you", "your",
})
# fmt: on
_K1 = 1.5
_B = 0.75
_TITLE_WEIGHT = 3
_MIN_TERMS = 2
_MIN_SHARE = 0.4


def terms_of(text: str) -> list[str]:
    out: list[str] = []
    for run in _WORDS.findall(text.lower()):
        if run.isascii() or len(run) == 1:
            out.append(run)
        else:
            out.extend(run[i : i + 2] for i in range(len(run) - 1))
    return [term for term in out if term not in _COMMON]


class KeywordIndex:
    def __init__(self, documents: Sequence[tuple[str, str]]) -> None:
        self._counts = [
            Counter([*terms_of(title) * _TITLE_WEIGHT, *terms_of(about)])
            for title, about in documents
        ]
        self._lengths = [sum(counts.values()) for counts in self._counts]
        self._average = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        seen = Counter(term for counts in self._counts for term in counts)
        total = len(self._counts)
        self._rarity = {
            term: math.log(1 + (total - found + 0.5) / (found + 0.5))
            for term, found in seen.items()
        }

    def ranked(self, query: str) -> list[tuple[int, float, int]]:
        wanted = set(terms_of(query))
        scored: list[tuple[int, float, int]] = []
        for index, counts in enumerate(self._counts):
            hits = [term for term in wanted if term in counts]
            if hits:
                score = sum(self._weight(term, index) for term in hits)
                scored.append((index, score, len(hits)))
        scored.sort(key=lambda row: (-row[1], row[0]))
        return scored

    def top(self, query: str, n: int) -> list[int]:
        scored = self.ranked(query)
        if not scored:
            return []
        needed = min(_MIN_TERMS, len(set(terms_of(query))))
        floor = scored[0][1] * _MIN_SHARE
        return [i for i, score, hits in scored if hits >= needed and score >= floor][:n]

    def _weight(self, term: str, index: int) -> float:
        count = self._counts[index][term]
        length = self._lengths[index] / self._average
        return self._rarity[term] * count * (_K1 + 1) / (count + _K1 * (1 - _B + _B * length))
