from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache
from types import ModuleType

__all__ = ["Tokenizer"]

_WORD = re.compile(r"[^\W_]")
_MAX_WORD = 100
_BUDGET = 900_000
_PER_WORD = 6

_lock = threading.Lock()


@lru_cache(maxsize=1)
def _jieba() -> ModuleType:
    import jieba

    with _lock:
        jieba.setLogLevel(logging.WARNING)
        jieba.initialize()
    return jieba


class Tokenizer:
    @staticmethod
    def words(text: str) -> list[str]:
        return [
            word
            for raw in _jieba().cut_for_search(text.lower())
            if (word := raw.strip()) and len(word) <= _MAX_WORD and _WORD.search(word)
        ]

    @classmethod
    def query(cls, text: str) -> list[str]:
        return list(dict.fromkeys(_jieba_exact(text)))

    @classmethod
    def document(cls, text: str) -> str:
        out: list[str] = []
        left = _BUDGET
        for word in cls.words(text):
            left -= len(word.encode()) + _PER_WORD
            if left < 0:
                break
            out.append(word)
        return " ".join(out)


def _jieba_exact(text: str) -> list[str]:
    return [
        word
        for raw in _jieba().cut(text.lower())
        if (word := raw.strip()) and len(word) <= _MAX_WORD and _WORD.search(word)
    ]
