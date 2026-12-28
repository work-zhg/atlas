from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ModelUnavailable
from ..index.embed_cache import CachedEmbedder
from ..index.keyword import KEYWORDS_PAYLOAD, Bm25Encoder, identifiers
from ..index.loader import point_texts
from ..index.vdb import Hit, QueryBatch, VectorFactory
from ..models.embedding import ModelHub
from ..ragdoc import Document
from .ranking import Ranking
from .recorder import RetrievalRecorder
from .rerank import cosine
from .target import IndexedDataset

__all__ = ["HybridRecall", "Lane"]

_CHILD_FANOUT = 4


@dataclass(frozen=True)
class Lane:
    ds: IndexedDataset
    text: str
    cfg: dict[str, Any]
    variant: int

    @property
    def model(self) -> tuple[str, str]:
        return self.ds.embedding_provider, self.ds.embedding_model

    @property
    def semantic(self) -> bool:
        return self.cfg["search_method"] != "full_text_search"


class HybridRecall:
    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: ModelHub,
        vectors: VectorFactory,
        redis: Any = None,
        query_ttl_s: int = 600,
    ) -> None:
        self._s = session
        self._registry = registry
        self._vectors = vectors
        self._redis = redis
        self._ttl = query_ttl_s

    async def release(self) -> None:
        await self._s.commit()

    def batch(self) -> QueryBatch:
        return self._vectors.batch()

    def embedder(self, ds: IndexedDataset) -> CachedEmbedder:
        model = self._registry.embedding(ds.embedding_provider, ds.embedding_model)
        return CachedEmbedder(model, redis=self._redis, query_ttl_s=self._ttl)

    async def recall(
        self,
        ds: IndexedDataset,
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        fuse: bool = False,
        qvec: list[float] | None = None,
        with_vectors: bool = True,
        batch: QueryBatch | None = None,
        **labels: Any,
    ) -> tuple[list[Hit], list[float] | None]:
        dsu = str(ds.uuid)
        store = self._vectors.for_collection(*ds.place, batch=batch)
        method = cfg["search_method"]
        top_k = cfg["top_k"] * (_CHILD_FANOUT if ds.doc_form == "hierarchical_model" else 1)
        threshold = (
            cfg["score_threshold"]
            if cfg["score_threshold_enabled"] and not cfg["reranking_enable"]
            else None
        )

        async def _semantic() -> list[Hit]:
            nonlocal qvec
            with rec.stage(
                "semantic",
                dataset_uuid=dsu,
                span_kind="RETRIEVER",
                top_k=top_k,
                vdb_threshold=threshold,
                **labels,
            ) as st:
                if qvec is None:
                    with rec.stage("embed_query", dataset_uuid=dsu, span_kind="EMBEDDING"):
                        qvec = await self.embedder(ds).embed_query(query)
                hits = await store.search_by_vector(
                    qvec,
                    top_k=top_k,
                    score_threshold=threshold,
                    conditions=conditions,
                    with_vectors=with_vectors,
                )
                st.set(hits)
            return hits

        async def _full_text() -> list[Hit]:
            with rec.stage(
                "full_text", dataset_uuid=dsu, span_kind="RETRIEVER", top_k=top_k, **labels
            ) as st:
                indices, values = Bm25Encoder.query(query)
                hits = await store.search_by_full_text(
                    indices, values, top_k=top_k, conditions=conditions
                )
                st.set(hits, query_terms=len(indices))
            return hits

        if method == "semantic_search":
            hits = await _semantic()
            hits = await self._identifier_recall(
                store, query, qvec, hits, rec, top_k=top_k, conditions=conditions, dsu=dsu, **labels
            )
        elif method == "full_text_search":
            hits = await _full_text()
        else:
            sem, ft = await asyncio.gather(_semantic(), _full_text())
            with rec.stage(
                "merged", dataset_uuid=dsu, method="rrf" if fuse else None, **labels
            ) as st:
                if fuse:
                    hits = Ranking.fuse([sem, ft], key=lambda h: h.id)
                else:
                    seen: set[str] = set()
                    hits = []
                    for h in [*sem, *ft]:
                        if h.id not in seen:
                            seen.add(h.id)
                            hits.append(h)
                st.set(hits)
        return hits, qvec

    @staticmethod
    async def _identifier_recall(
        store: Any,
        query: str,
        qvec: list[float] | None,
        hits: list[Hit],
        rec: RetrievalRecorder,
        *,
        top_k: int,
        conditions: Any,
        dsu: str,
        **labels: Any,
    ) -> list[Hit]:
        codes = identifiers(query)
        if not codes:
            return hits
        with rec.stage(
            "identifier_recall", dataset_uuid=dsu, span_kind="RETRIEVER", top_k=top_k, **labels
        ) as st:
            indices, values = Bm25Encoder.identifiers(codes)
            found = await store.search_by_full_text(
                indices, values, top_k=top_k, conditions=conditions
            )
            seen = {h.id for h in hits}
            extra = [h for h in found if h.id not in seen]
            for h in extra:
                h.score = cosine(qvec, h.vector) if qvec and h.vector is not None else 0.0
                h.similarity = h.score
            st.set(extra, codes=",".join(codes))
        return [*hits, *extra]

    @staticmethod
    def documents(hits: list[Hit], contents: dict[str, tuple[str, str]]) -> list[Document]:
        docs: list[Document] = []
        for h in hits:
            found = contents.get(h.id)
            if found is None:
                continue
            raw, embed = found
            payload = dict(h.payload)
            keywords = payload.pop(KEYWORDS_PAYLOAD, None)
            docs.append(
                Document(
                    page_content=embed,
                    metadata={**payload, "point_id": h.id, "score": h.score, "raw": raw},
                    vector=h.vector,
                    keywords=list(keywords) if keywords is not None else None,
                    similarity=h.similarity,
                )
            )
        return docs

    async def contents(self, hits: list[Hit]) -> dict[str, tuple[str, str]]:
        out = await point_texts(self._s, hits)
        await self.release()
        return out

    async def query_vectors(
        self, lanes: Sequence[Lane], rec: RetrievalRecorder
    ) -> tuple[
        dict[tuple[tuple[str, str], str], list[float]], dict[tuple[str, str], ModelUnavailable]
    ]:
        wanted: dict[tuple[str, str], tuple[IndexedDataset, dict[str, None]]] = {}
        for lane in lanes:
            if lane.semantic:
                wanted.setdefault(lane.model, (lane.ds, {}))[1][lane.text] = None
        vecs: dict[tuple[tuple[str, str], str], list[float]] = {}
        down: dict[tuple[str, str], ModelUnavailable] = {}
        # 逐个：不同的向量模型，各调各的
        for model, (ds, texts) in wanted.items():
            try:
                with rec.stage("embed_query", span_kind="EMBEDDING"):
                    found = await self.embedder(ds).embed_queries(list(texts))
            except ModelUnavailable as exc:
                down[model] = exc
                continue
            vecs |= {(model, text): vec for text, vec in found.items()}
        return vecs, down
