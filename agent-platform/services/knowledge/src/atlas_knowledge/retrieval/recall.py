"""召回：几个库 × 几个表述，在向量库里找候选（point 级），再把正文一次取回。"""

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

#: 父子分段时子块候选数 = top_k × 它
_CHILD_FANOUT = 4


@dataclass(frozen=True)
class Lane:
    """一路召回：一个库、一个表述。"""

    ds: IndexedDataset
    text: str
    cfg: dict[str, Any]
    variant: int

    @property
    def model(self) -> tuple[str, str]:
        return self.ds.embedding_provider, self.ds.embedding_model

    @property
    def semantic(self) -> bool:
        """要不要查询向量。"""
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
        """读完就把数据库连接交还连接池：接下来要调模型、向量库，别占着连接干等（多人验证
        2026-12-14 #3：并发检索时连接大多停在 idle in transaction，池被占满）。

        检索这一路只读（检索记录最后才写），提交即可；之后再读会重新借一个连接。
        """
        await self._s.commit()

    def batch(self) -> QueryBatch:
        """几路一起召回时共用：同一张表里的几个库合成一次请求。"""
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
        """向量库召回（point 级），返回 (命中, 查询向量)。

        只访问向量库、不用数据库会话：多库时可以并发。

        conditions：检索范围（权限、版本时效、元数据）的附加过滤。
        fuse：多表述召回的一路（不重排）：混合检索两路用 RRF 合并，排名才有意义。
        qvec：调用方已经算好的查询向量（多库并发时同一个模型只算一次）。
        with_vectors：语义命中带不带稠密向量（重排、MMR 才用得上）。
        batch：和同时召回的别的几路合成批量请求（各路的查法、设置不变）。
        labels：写进各环节记录（表述序号 variant、子问题 branch）。
        """
        dsu = str(ds.uuid)
        store = self._vectors.for_collection(*ds.place, batch=batch)
        method = cfg["search_method"]
        # ★ 父子分段的命中单位是子块，而 top_k 是按父块算的：同一父块的几个子块会在组装时去重，
        #   只取 top_k 个子块常常凑不满 top_k 个父块。多取一些候选，组装后再截断
        top_k = cfg["top_k"] * (_CHILD_FANOUT if ds.doc_form == "hierarchical_model" else 1)
        # 语义检索单独使用、不重排时，阈值直接交给向量库
        threshold = (
            cfg["score_threshold"]
            if cfg["score_threshold_enabled"] and not cfg["reranking_enable"]
            else None
        )

        async def _semantic() -> list[Hit]:
            nonlocal qvec
            # 查询向量是语义召回的一部分：嵌在它下面（也保证两路并发时环节顺序稳定）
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
        """只开了语义检索、问题里又有编号（RD_API-7120）时，再按整个编号做一次全文召回补进来。

        向量分不清号码相近的编号，按编号查文档常召回 RD_API-7196 这样的（多人验证 2026-12-14
        #10）。补进来的按查询向量的余弦给分，和语义召回同一个尺度；不受分数阈值限制 —— 编号完全
        一样就是要找的。全文召回已经开着的（混合、全文）分词里本来就有整个编号，不用另查。
        """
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
            st.set(extra, codes=",".join(codes))
        return [*hits, *extra]

    @staticmethod
    def documents(hits: list[Hit], contents: dict[str, tuple[str, str]]) -> list[Document]:
        """命中 → 候选（带正文）。库里已删、向量库还没清的残留跳过。"""
        docs: list[Document] = []
        for h in hits:
            found = contents.get(h.id)
            if found is None:
                continue
            raw, embed = found
            payload = dict(h.payload)
            # 入库时算好的加权重排关键词（老数据没有，重排时现算）
            keywords = payload.pop(KEYWORDS_PAYLOAD, None)
            # ★ 重排用「前缀 + 原文」打分（带标题路径更准）；返回给前端与模型的用原文
            docs.append(
                Document(
                    page_content=embed,
                    metadata={**payload, "point_id": h.id, "score": h.score, "raw": raw},
                    vector=h.vector,
                    keywords=list(keywords) if keywords is not None else None,
                )
            )
        return docs

    async def contents(self, hits: list[Hit]) -> dict[str, tuple[str, str]]:
        """point id → (原文, 建向量用的文本)。"""
        out = await point_texts(self._s, hits)
        await self.release()  # 接下来重排
        return out

    async def query_vectors(
        self, lanes: Sequence[Lane], rec: RetrievalRecorder
    ) -> tuple[
        dict[tuple[tuple[str, str], str], list[float]], dict[tuple[str, str], ModelUnavailable]
    ]:
        """→（（向量模型，文本）→ 查询向量，不可用的模型 → 原因）。每个模型只调一次。"""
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
