from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import Counter
from functools import lru_cache

__all__ = [
    "KEYWORDS_PAYLOAD",
    "Bm25Encoder",
    "extract_keywords",
    "identifiers",
    "query_keywords",
    "rerank_keywords",
    "tokenize",
]

logger = logging.getLogger(__name__)

_K1 = 1.2
_B = 0.75
_AVG_LEN = 256.0
_QUERIES = 256

_STOPWORDS_TEXT = """
的 了 和 是 在 我 有 就 不 人 都 一 一个 上 也 很 到 说 要 去 你 会 着
没有 看 好 自己 这 那 之 与 及 其 或 等 被 把 让 向 从 对 而 但 并 如
若 于 为 以 中 个 们 这个 那个 什么 怎么 如何 吗 呢 吧 啊 哦 呀
a an the and or but if of to in on at by for with from as is are was were be been being it this that
these those i you he she we they what which who whom how why when where do does did not no can will
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())

_WORD = re.compile(r"[^\W_]", re.UNICODE)
_IDENT = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+(?![A-Za-z0-9_])")
_init_lock = threading.Lock()
_ready = False


def _jieba():
    global _ready
    import jieba

    if not _ready:
        with _init_lock:
            if not _ready:
                jieba.setLogLevel(logging.WARNING)
                jieba.initialize()
                _ready = True
    return jieba


def identifiers(text: str) -> list[str]:
    found = (
        m.group(0).lower()
        for m in _IDENT.finditer(text)
        if any(c.isalpha() for c in m.group(0)) and any(c.isdigit() for c in m.group(0))
    )
    return list(dict.fromkeys(found))


def tokenize(text: str) -> list[str]:
    jieba = _jieba()
    out: list[str] = []
    for tok in jieba.lcut_for_search(text.lower()):
        tok = tok.strip()
        if not tok or tok in STOPWORDS or not _WORD.search(tok):
            continue
        out.append(tok)
    out.extend(identifiers(text))
    return out


def extract_keywords(text: str, top_k: int | None = 10) -> list[str]:
    _jieba()
    import jieba.analyse

    words = jieba.analyse.extract_tags(text, topK=top_k or 20)
    return [w for w in words if w.lower() not in STOPWORDS]


KEYWORDS_PAYLOAD = "kw"


def rerank_keywords(text: str) -> list[str]:
    return extract_keywords(text, None)


def _token_id(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest(), "little")


@lru_cache(maxsize=_QUERIES)
def _query_tokens(text: str) -> tuple[int, ...]:
    return tuple(dict.fromkeys(_token_id(t) for t in tokenize(text)))


@lru_cache(maxsize=_QUERIES)
def query_keywords(text: str) -> tuple[str, ...]:
    return tuple(extract_keywords(text, None))


class Bm25Encoder:
    @staticmethod
    def document(text: str) -> tuple[list[int], list[float]]:
        tokens = tokenize(text)
        if not tokens:
            return [], []
        counts: Counter[int] = Counter(_token_id(t) for t in tokens)
        doc_len = len(tokens)
        norm = _K1 * (1 - _B + _B * doc_len / _AVG_LEN)
        indices = list(counts)
        values = [counts[i] * (_K1 + 1) / (counts[i] + norm) for i in indices]
        return indices, values

    @staticmethod
    def query(text: str) -> tuple[list[int], list[float]]:
        ids = list(_query_tokens(text))
        return ids, [1.0] * len(ids)

    @staticmethod
    def identifiers(codes: list[str]) -> tuple[list[int], list[float]]:
        ids = list(dict.fromkeys(_token_id(c) for c in codes))
        return ids, [1.0] * len(ids)
