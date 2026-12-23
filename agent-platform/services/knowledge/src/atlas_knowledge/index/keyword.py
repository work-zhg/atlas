"""中文分词、关键词与 BM25 稀疏向量。

    tokenize()        jieba 搜索引擎模式分词，去停用词与标点，再加上整个的编号（BM25 的词表）
    identifiers()     文本里的编号（RD_API-7120、HT-2025-0381、INC-20260312）
    extract_keywords() jieba TF-IDF 关键词（加权重排用，同 Dify JiebaKeywordTableHandler）
    Bm25Encoder.document() / Bm25Encoder.query()  稀疏向量，写进 Qdrant 的 bm25 向量

★ 为什么不用 fastembed 的 Qdrant/bm25：它的 SimpleTokenizer 按非单词字符切，中文整句会变成
  一个 token。这里做的事与它相同 —— 文档侧给每个词 BM25 的 TF 部分，查询侧每个词权重 1，
  IDF 交给 Qdrant 的 IDF modifier 在检索时按全集合统计 —— 只是分词换成 jieba。
★ 词 id 用 blake2b 取 4 字节（Qdrant 稀疏向量下标是 uint32）。碰撞概率在知识库规模下可忽略，
  且碰撞只会让两个词共享权重，不会出错。
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import Counter

__all__ = [
    "KEYWORDS_PAYLOAD",
    "Bm25Encoder",
    "extract_keywords",
    "identifiers",
    "rerank_keywords",
    "tokenize",
]

logger = logging.getLogger(__name__)

#: BM25 参数（同 fastembed Bm25 的默认）
_K1 = 1.2
_B = 0.75
_AVG_LEN = 256.0

_STOPWORDS_TEXT = """
的 了 和 是 在 我 有 就 不 人 都 一 一个 上 也 很 到 说 要 去 你 会 着
没有 看 好 自己 这 那 之 与 及 其 或 等 被 把 让 向 从 对 而 但 并 如
若 于 为 以 中 个 们 这个 那个 什么 怎么 如何 吗 呢 吧 啊 哦 呀
a an the and or but if of to in on at by for with from as is are was were be been being it this that
these those i you he she we they what which who whom how why when where do does did not no can will
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())

_WORD = re.compile(r"[^\W_]", re.UNICODE)
#: 编号：字母数字段用 - 或 _ 连起来，既有字母又有数字（日期、纯数字串不算）
#: 边界只看 ASCII：中文里紧挨着写的（XX公司RD_API-7120文档）也要认出来
_IDENT = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+(?![A-Za-z0-9_])")
_init_lock = threading.Lock()
_ready = False


def _jieba():  # type: ignore[no-untyped-def]
    """首次使用时初始化 jieba（加载词典约 1 秒），并关掉它的日志。"""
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
    """文本里的编号（小写、去重、保持出现顺序）。"""
    found = (
        m.group(0).lower()
        for m in _IDENT.finditer(text)
        if any(c.isalpha() for c in m.group(0)) and any(c.isdigit() for c in m.group(0))
    )
    return list(dict.fromkeys(found))


def tokenize(text: str) -> list[str]:
    """jieba 分出来的词，再加上整个的编号。

    ★ 编号 jieba 会拆成 rd / api / 7120：号码相近的文档（RD_API-7196）拆出来的词几乎一样，按编号
      查文档命中率很低（多人验证 2026-12-14 #10）。整个编号多算一个词，只有编号完全一样才命中，
      在全集合里又很少见（IDF 高），排得上去。已经入库的文档要重新入库才有这个词。
    """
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


#: 向量库 payload 里存「加权重排用的关键词」的键：入库时算好，检索时直接用
KEYWORDS_PAYLOAD = "kw"


def rerank_keywords(text: str) -> list[str]:
    """加权重排的关键词（retrieval/rerank.py）。入库时算好存进 payload，检索时没有（老数据）再现算：
    两边必须是同一个算法，排序才和现算时一样。

    ★ 现算要分词，一个候选约 2 ms：查 60 个库的混合检索每次约 3 千个候选，光这一步就 6 秒多
      （T4 向量模型评测 2026-12-15）。
    """
    return extract_keywords(text, None)


def _token_id(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest(), "little")


class Bm25Encoder:
    """BM25 稀疏向量：文档侧给词频部分，查询侧每个词权重 1，IDF 交给向量库按 collection 统计。"""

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
        ids = list(dict.fromkeys(_token_id(t) for t in tokenize(text)))
        return ids, [1.0] * len(ids)

    @staticmethod
    def identifiers(codes: list[str]) -> tuple[list[int], list[float]]:
        """只按整个编号查的稀疏向量（编号召回：语义检索分不清号码相近的编号）。"""
        ids = list(dict.fromkeys(_token_id(c) for c in codes))
        return ids, [1.0] * len(ids)
