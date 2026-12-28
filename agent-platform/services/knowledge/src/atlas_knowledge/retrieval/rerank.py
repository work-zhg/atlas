from __future__ import annotations

import asyncio
import math
from collections import Counter
from collections.abc import Sequence

import numpy as np

from ..index.keyword import identifiers, query_keywords, rerank_keywords
from ..models.embedding import Reranker
from ..ragdoc import Document

__all__ = ["cosine", "model_rerank", "reorder", "weight_rerank"]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    va, vb = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom else 0.0


def _keywords(doc: Document) -> list[str]:
    if doc.keywords is None:
        doc.keywords = rerank_keywords(doc.page_content)
    return doc.keywords


def _keyword_scores(query: str, documents: list[Document]) -> list[float]:
    query_kw = query_keywords(query)
    docs_kw = [_keywords(d) for d in documents]
    total = len(documents)
    df = Counter(k for kws in docs_kw for k in set(kws))
    idf = {k: math.log((1 + total) / (1 + n)) + 1 for k, n in df.items()}
    q_vec = {k: c * idf.get(k, 0.0) for k, c in Counter(query_kw).items()}

    def _cos(v1: dict[str, float], v2: dict[str, float]) -> float:
        num = sum(v1[k] * v2[k] for k in set(v1) & set(v2))
        den = math.sqrt(sum(x * x for x in v1.values())) * math.sqrt(
            sum(x * x for x in v2.values())
        )
        return num / den if den else 0.0

    codes = set(identifiers(query))

    def _named(doc: Document) -> float:
        return len(codes & set(identifiers(doc.page_content))) / len(codes) if codes else 0.0

    return [
        max(_cos(q_vec, {k: c * idf.get(k, 0.0) for k, c in Counter(kws).items()}), _named(doc))
        for doc, kws in zip(documents, docs_kw, strict=True)
    ]


def _fill_similarity(query_vector: list[float], documents: list[Document]) -> None:
    left = [d for d in documents if d.similarity is None and d.vector is not None]
    if not left:
        return
    vectors = np.array([d.vector for d in left], dtype=np.float64)
    query = np.asarray(query_vector, dtype=np.float64)
    norms = np.linalg.norm(vectors, axis=1) * np.linalg.norm(query)
    dots = vectors @ query
    found = np.divide(dots, norms, out=np.zeros_like(dots), where=norms > 0)
    for doc, similarity in zip(left, found.tolist(), strict=True):
        doc.similarity = similarity


def weight_rerank(
    query: str,
    query_vector: list[float] | None,
    documents: list[Document],
    *,
    vector_weight: float,
    keyword_weight: float,
) -> list[Document]:
    if not documents:
        return []
    if query_vector is not None:
        _fill_similarity(query_vector, documents)
    kw = _keyword_scores(query, documents)
    for doc, k in zip(documents, kw, strict=True):
        doc.metadata["score"] = vector_weight * (doc.similarity or 0.0) + keyword_weight * k
    return sorted(documents, key=lambda d: d.metadata["score"], reverse=True)


async def model_rerank(reranker: Reranker, query: str, documents: list[Document]) -> list[Document]:
    if not documents:
        return []
    scores = await asyncio.to_thread(reranker.rerank, query, [d.page_content for d in documents])
    for doc, s in zip(documents, scores, strict=True):
        doc.metadata["score"] = s
    return sorted(documents, key=lambda d: d.metadata["score"], reverse=True)


def reorder[T](items: list[T]) -> list[T]:
    return items[::2] + items[1::2][::-1]
