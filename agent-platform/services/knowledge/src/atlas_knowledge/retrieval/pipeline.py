"""检索（参考 Dify datasource/retrieval_service.py 与 retrieval/dataset_retrieval.py）。

单库 RetrievalService.retrieve：
    semantic_search    查询向量 → Qdrant 稠密检索
    full_text_search   jieba 分词 → Qdrant BM25 稀疏检索
    hybrid_search      两路并行 → 按 point 去重 → 重排（必须）
    → 重排（模型 / 加权，可选）→ 分数阈值 → top_k
    → 组装：子块命中回到父分段（分段分数 = 命中子块的最高分），附命中子块

多库 multiple_retrieve：各库并发召回（每库按自己的检索方式）→ 合并 → 统一重排（可选）→ top_k。

企业级扩展（doc/knowledge-enterprise-design.html §7）：
    查询理解（retrieval/query.py）给出 QueryPlan：多个表述（改写、多查询、HyDE）各自召回，
    RRF（倒数排名融合）合并后再重排；复合问题拆成子问题各走一遍，结果按子问题分组、再 RRF 合并
    检索范围（retrieval/filters.py）：版本与时效、元数据过滤，作为召回的附加过滤
    多样性：MMR（重排后、组装前，point 级）→ 每文档上限 → 相邻分段合并（组装后，分段级）

每个环节经 RetrievalRecorder 记下候选并开 span（retrieval/recorder.py）：
    query_understanding → semantic / full_text（各表述）→ merged（混合去重 / RRF）→ rerank
    → threshold → diversity → assemble → final
多库时各库的环节带 dataset_uuid，再加跨库的 merged / rerank / threshold。
子问题的环节带 branch（子问题序号）。
"""

from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset, Segment
from ..db.models import Document as DocRow
from ..errors import Invalid, ModelUnavailable
from ..index.embed_cache import CacheEmbedding
from ..index.keyword import KEYWORDS_PAYLOAD, bm25_query, identifier_query, identifiers
from ..index.loader import CHILD_KINDS, point_texts
from ..index.vdb import Hit, VectorFactory
from ..models.embedding import ModelRegistry
from ..ragdoc import Document
from .query import QueryPlan
from .recorder import RetrievalRecorder
from .rerank import cosine, model_rerank, weight_rerank

__all__ = [
    "DEFAULT_RETRIEVAL_CONFIG",
    "RetrievalService",
    "RetrievedSegment",
    "normalize_retrieval_config",
]

logger = logging.getLogger(__name__)

SEARCH_METHODS = ("semantic_search", "full_text_search", "hybrid_search")
#: 父子分段时子块候选数 = top_k × 它
_CHILD_FANOUT = 4
#: 多库检索时同时查几个库（每次请求）
_RECALL_CONCURRENCY = 8

#: 同 Dify 的默认检索设置
DEFAULT_RETRIEVAL_CONFIG: dict[str, Any] = {
    "search_method": "semantic_search",
    "top_k": 4,
    "score_threshold_enabled": False,
    "score_threshold": 0.5,
    "reranking_enable": False,
    "reranking_mode": "weighted_score",
    "reranking_model": {"provider": "fastembed", "model": ""},
    "weights": {
        "vector_setting": {"vector_weight": 0.7},
        "keyword_setting": {"keyword_weight": 0.3},
    },
    # ── 查询理解（§7.1）。对话改写在有历史且问题含指代 / 过短时自动做，不用开关
    "multi_query": False,
    #: 自适应多查询：首轮最高分低于它时自动生成多个表述再检索一次；0 = 关
    "adaptive_multi_query_threshold": 0.0,
    "hyde": False,
    "decompose": False,
    #: 库里定义了允许抽取的元数据字段时，从问题里抽过滤条件
    "filter_extraction": True,
    #: 一次查的库超过这个数才先让模型按介绍挑库。★ 挑一次库要 1–3 秒（模型不可用时更久），
    #: 而 20 个库并发召回也就一两百毫秒：库不多时全查更快、召回也更全（多知识集压测 2026-12-15）
    "routing_threshold": 20,
    # ── 结果多样性（§7.3）
    #: 同一文档最多返回几个分段；0 = 不限
    "max_per_document": 0,
    "mmr_enable": False,
    #: MMR 的 λ：越大越偏相关性，越小越偏多样性
    "mmr_lambda": 0.7,
    #: 同一文档里位置相邻、都命中的分段合并成一个结果
    "merge_adjacent": False,
}

_RRF_K = 60
_BOOLS = ("multi_query", "hyde", "decompose", "filter_extraction", "mmr_enable", "merge_adjacent")


#: 新建库的默认检索方式。★ 只用于新建库：请求里没给的项仍按 DEFAULT_RETRIEVAL_CONFIG（语义）补，
#: 否则只传 top_k 的多库请求（Atlas）会变成合并后再整体重排。混合检索在专有名词明确的问题上
#: 明显更好（分段与检索评估 2026-12-15：本集前 4 命中 90.6% → 95.7%，前 10 命中 → 99.3%）
NEW_DATASET_SEARCH_METHOD = "hybrid_search"
#: 向量模型（库里记的模型名）→ 建议门槛：新建库时默认开启，按检索方式各一个系统参数。
#: 只登记校准过的模型，没登记的不开；换模型、重新校准时运营在系统参数里改，不用发版。
#: 默认值是到 2026-12-16 为止校准过的（JavaGuide 的 139 个真人问题 + 30 个无关问题）：
#:   bge-small-zh-v1.5   语义 0.55、混合 0.42 都不损失召回，六成以上的无关问题查空
#:   qwen3-embedding-4b  语义 0.50 正例全保留、无关问题全挡住；混合没校准，不给
#: 关键词检索的分数是 BM25 原始分，没有通用尺度，不给
SEMANTIC_THRESHOLDS = ConfigKey(
    "retrieval.threshold.semantic_search",
    dict[str, float],
    default={"BAAI/bge-small-zh-v1.5": 0.55, "qwen3-embedding-4b": 0.50},
    description="新建知识库按向量模型默认开的语义检索门槛（模型名 → 门槛，只填校准过的）",
)
HYBRID_THRESHOLDS = ConfigKey(
    "retrieval.threshold.hybrid_search",
    dict[str, float],
    default={"BAAI/bge-small-zh-v1.5": 0.42},
    description="新建知识库按向量模型默认开的混合检索门槛（模型名 → 门槛，只填校准过的）",
)
_THRESHOLD_KEYS = {"semantic_search": SEMANTIC_THRESHOLDS, "hybrid_search": HYBRID_THRESHOLDS}


async def suggested_thresholds(config: AppConfig, model: str) -> dict[str, float]:
    """这个向量模型各检索方式登记过的建议门槛（没登记的检索方式不在里面）。"""
    values = await config.get_many(*_THRESHOLD_KEYS.values())
    return {m: v[model] for m, v in zip(_THRESHOLD_KEYS, values, strict=True) if model in v}


def new_dataset_retrieval_config(
    raw: dict[str, Any] | None, *, suggested: Mapping[str, float]
) -> dict[str, Any]:
    """新建库的检索设置：没给检索方式默认混合；没给门槛时按建议值开启（suggested_thresholds）。"""
    raw = dict(raw or {})
    if not raw.get("search_method"):
        raw["search_method"] = NEW_DATASET_SEARCH_METHOD
    threshold = suggested.get(raw["search_method"])
    if threshold is not None and raw.get("score_threshold_enabled") is None:
        raw["score_threshold_enabled"] = True
        raw.setdefault("score_threshold", threshold)
    return normalize_retrieval_config(raw)


def normalize_retrieval_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_RETRIEVAL_CONFIG)
    for key, value in (raw or {}).items():
        if key in cfg and value is not None:
            cfg[key] = value
    if cfg["search_method"] not in SEARCH_METHODS:
        raise Invalid(f"不支持的检索方式：{cfg['search_method']}")
    try:
        cfg["top_k"] = int(cfg["top_k"])
        cfg["score_threshold"] = float(cfg["score_threshold"])
    except (TypeError, ValueError) as exc:
        raise Invalid("top_k / score_threshold 格式错误") from exc
    if not 1 <= cfg["top_k"] <= 20:
        raise Invalid("top_k 须在 1 ~ 20 之间")
    if not 0 <= cfg["score_threshold"] <= 1:
        raise Invalid("score_threshold 须在 0 ~ 1 之间")
    for key in _BOOLS:
        cfg[key] = bool(cfg[key])
    try:
        cfg["max_per_document"] = int(cfg["max_per_document"])
        cfg["mmr_lambda"] = float(cfg["mmr_lambda"])
        cfg["routing_threshold"] = int(cfg["routing_threshold"])
        cfg["adaptive_multi_query_threshold"] = float(cfg["adaptive_multi_query_threshold"])
    except (TypeError, ValueError) as exc:
        raise Invalid("max_per_document / mmr_lambda / routing_threshold 格式错误") from exc
    if not 0 <= cfg["adaptive_multi_query_threshold"] <= 1:
        raise Invalid("adaptive_multi_query_threshold 须在 0 ~ 1 之间")
    if cfg["max_per_document"] < 0 or not 0 <= cfg["mmr_lambda"] <= 1:
        raise Invalid("max_per_document 须 ≥ 0，mmr_lambda 须在 0 ~ 1 之间")
    if cfg["reranking_mode"] not in ("reranking_model", "weighted_score"):
        raise Invalid("reranking_mode 只能是 reranking_model 或 weighted_score")
    # ★ 混合检索必须重排：两路分数（余弦 / BM25）不可直接比较（同 Dify）
    if cfg["search_method"] == "hybrid_search":
        cfg["reranking_enable"] = True
    if cfg["reranking_enable"] and cfg["reranking_mode"] == "weighted_score":
        try:
            vw = float(cfg["weights"]["vector_setting"]["vector_weight"])
            kw = float(cfg["weights"]["keyword_setting"]["keyword_weight"])
        except (KeyError, TypeError, ValueError) as exc:
            raise Invalid("加权重排需要 weights.vector_setting / keyword_setting") from exc
        if vw < 0 or kw < 0 or abs(vw + kw - 1.0) > 1e-6:
            raise Invalid("向量权重与关键词权重之和须为 1")
    return cfg


@dataclass
class RetrievedSegment:
    dataset_uuid: str
    dataset_name: str
    document_uuid: str
    document_name: str
    segment_uuid: str
    position: int
    content: str
    score: float
    child_chunks: list[dict[str, Any]] = field(default_factory=list)
    title_path: list[str] = field(default_factory=list)
    #: 引用定位：{pages, boxes, assets}（DocIR 入库的文档才有）
    source_locator: dict[str, Any] | None = None
    #: 相邻合并进来的其他分段（§7.3）
    merged_segments: list[str] = field(default_factory=list)
    #: 文档版本与时效（§7.5）：{is_current, valid_from, valid_to}
    document_version: dict[str, Any] | None = None
    #: 相邻合并后的末位置
    position_end: int | None = None
    #: 复合问题时命中的子问题序号
    sub_question: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_uuid": self.dataset_uuid,
            "dataset_name": self.dataset_name,
            "document_uuid": self.document_uuid,
            "document_name": self.document_name,
            "segment_uuid": self.segment_uuid,
            "position": self.position,
            "content": self.content,
            "title_path": self.title_path,
            "score": round(self.score, 6),
            "child_chunks": self.child_chunks,
            "source_locator": self.source_locator,
            "merged_segments": self.merged_segments,
            "document_version": self.document_version,
            "sub_question": self.sub_question,
        }


class RetrievalService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: ModelRegistry,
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

    def _embedder(self, ds: Dataset) -> CacheEmbedding:
        model = self._registry.embedding(ds.embedding_provider, ds.embedding_model)
        return CacheEmbedding(model, redis=self._redis, query_ttl_s=self._ttl)

    # ------------------------------------------------------------------ 单库

    async def _hits(
        self,
        ds: Dataset,
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        fuse: bool = False,
        qvec: list[float] | None = None,
        with_vectors: bool = True,
        **labels: Any,
    ) -> tuple[list[Hit], list[float] | None]:
        """向量库召回（point 级），返回 (命中, 查询向量)。

        只访问向量库、不用数据库会话：多库时可以并发。

        conditions：检索范围（权限、版本时效、元数据）的附加过滤。
        fuse：多表述召回的一路（不重排）：混合检索两路用 RRF 合并，排名才有意义。
        qvec：调用方已经算好的查询向量（多库并发时同一个模型只算一次）。
        with_vectors：语义命中带不带稠密向量（重排、MMR 才用得上）。
        labels：写进各环节记录（表述序号 variant、子问题 branch）。
        """
        dsu = str(ds.uuid)
        store = self._vectors.for_collection(ds.collection_name)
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
                        qvec = await self._embedder(ds).embed_query(query)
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
                indices, values = bm25_query(query)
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
                    hits = rrf([sem, ft], key=lambda h: h.id)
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
    def _docs(hits: list[Hit], contents: dict[str, tuple[str, str]]) -> list[Document]:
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

    async def _scored(
        self,
        ds: Dataset,
        query: str,
        docs: list[Document],
        qvec: list[float] | None,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        **labels: Any,
    ) -> list[Document]:
        """库内重排 + 分数阈值（按这个库自己的检索设置）。"""
        if not (cfg["reranking_enable"] and docs):
            return docs
        dsu = str(ds.uuid)
        if cfg["reranking_mode"] == "weighted_score" and qvec is None:
            with rec.stage("embed_query", dataset_uuid=dsu, span_kind="EMBEDDING"):
                qvec = await self._embedder(ds).embed_query(query)
        docs = await self._rerank(cfg, query, docs, qvec, rec, dataset_uuid=dsu, **labels)
        return self._threshold(cfg, docs, rec, dataset_uuid=dsu, **labels)

    async def _candidates(
        self,
        ds: Dataset,
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        fuse: bool = False,
        with_vectors: bool | None = None,
        **labels: Any,
    ) -> list[Document]:
        """单库召回候选（point 级）：召回 → 取正文 → 重排 → 阈值。

        with_vectors：None = 按这个库的设置判断要不要（_needs_vectors）。
        """
        if with_vectors is None:
            with_vectors = _needs_vectors(cfg)
        hits, qvec = await self._hits(
            ds,
            query,
            cfg,
            rec,
            conditions=conditions,
            fuse=fuse,
            with_vectors=with_vectors,
            **labels,
        )
        docs = self._docs(hits, await self._point_contents(hits))
        return await self._scored(ds, query, docs, qvec, cfg, rec, **labels)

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
            indices, values = identifier_query(codes)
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
    def _identifier_first(
        query: str, result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        """问题里有编号时，文档名或标题路径里正好是这个编号的排最前（只调顺序，不改分数）。

        号码相近的文档向量分数差不多，正主常排在后面被截掉（多人验证 2026-12-14 #10）。
        """
        codes = set(identifiers(query))
        if not codes or not result:
            return result

        def exact(r: RetrievedSegment) -> bool:
            return bool(codes & set(identifiers(" ".join([r.document_name, *r.title_path]))))

        first = [r for r in result if exact(r)]
        if not first:
            return result
        with rec.stage("identifier_first", codes=",".join(sorted(codes)), **labels) as st:
            result = [*first, *(r for r in result if not exact(r))]
            st.set(result)
        return result

    async def _rerank(
        self,
        cfg: dict[str, Any],
        query: str,
        docs: list[Document],
        qvec: list[float] | None,
        rec: RetrievalRecorder,
        *,
        dataset_uuid: str | None = None,
        **labels: Any,
    ) -> list[Document]:
        mode = cfg["reranking_mode"]
        model = (cfg.get("reranking_model") or {}).get("model") or None
        with rec.stage(
            "rerank",
            dataset_uuid=dataset_uuid,
            span_kind="RERANKER",
            mode=mode,
            model=model if mode == "reranking_model" else None,
            **labels,
        ) as st:
            if mode == "reranking_model":
                try:
                    docs = await self._model_rerank(cfg, query, docs)
                except ModelUnavailable as exc:
                    # 重排是锦上添花：模型不可用时按召回的顺序给，不让整次检索失败
                    logger.warning("重排降级为不重排：%s", exc.message)
                    st.attrs["degraded"] = exc.message
            else:
                assert qvec is not None
                w = cfg["weights"]
                docs = weight_rerank(
                    query,
                    qvec,
                    docs,
                    vector_weight=float(w["vector_setting"]["vector_weight"]),
                    keyword_weight=float(w["keyword_setting"]["keyword_weight"]),
                )
            st.set(docs)
        return docs

    @staticmethod
    def _threshold(
        cfg: dict[str, Any],
        docs: list[Document],
        rec: RetrievalRecorder,
        *,
        dataset_uuid: str | None = None,
        **labels: Any,
    ) -> list[Document]:
        if not cfg["score_threshold_enabled"]:
            return docs
        with rec.stage(
            "threshold", dataset_uuid=dataset_uuid, threshold=cfg["score_threshold"], **labels
        ) as st:
            docs = [d for d in docs if d.metadata["score"] >= cfg["score_threshold"]]
            st.set(docs)
        return docs

    async def _model_rerank(
        self, cfg: dict[str, Any], query: str, docs: list[Document]
    ) -> list[Document]:
        spec = cfg.get("reranking_model") or {}
        model = spec.get("model") or ""
        if not model:
            raise Invalid("重排模型未配置")
        provider = spec.get("provider") or "fastembed"
        reranker = await asyncio.to_thread(self._registry.reranker, model, provider)
        return await model_rerank(reranker, query, docs)

    async def _point_contents(self, hits: list[Hit]) -> dict[str, tuple[str, str]]:
        """point id → (原文, 建向量用的文本)。"""
        out = await point_texts(self._s, hits)
        await self.release()  # 接下来重排
        return out

    async def _assemble(
        self, datasets: dict[str, Dataset], docs: list[Document]
    ) -> list[RetrievedSegment]:
        """point 级候选 → 分段级结果（保持分数顺序）。"""
        seg_ids = list(dict.fromkeys(UUID(d.metadata["segment_uuid"]) for d in docs))
        if not seg_ids:
            return []
        segs = {
            str(s.uuid): s
            for s in (await self._s.scalars(select(Segment).where(Segment.uuid.in_(seg_ids)))).all()
        }
        doc_ids = {s.document_uuid for s in segs.values()}
        rows = (
            await self._s.execute(
                select(
                    DocRow.uuid, DocRow.name, DocRow.is_current, DocRow.valid_from, DocRow.valid_to
                ).where(DocRow.uuid.in_(doc_ids))
            )
        ).all()
        names = {str(r[0]): r[1] for r in rows}
        versions = {
            str(r[0]): {
                "is_current": r[2],
                "valid_from": r[3].isoformat() if r[3] else None,
                "valid_to": r[4].isoformat() if r[4] else None,
            }
            for r in rows
        }
        out: dict[str, RetrievedSegment] = {}
        for d in docs:
            sid = d.metadata["segment_uuid"]
            seg = segs.get(sid)
            if seg is None:
                continue
            score = float(d.metadata["score"])
            item = out.get(sid)
            if item is None:
                ds = datasets[str(seg.dataset_uuid)]
                item = RetrievedSegment(
                    dataset_uuid=str(seg.dataset_uuid),
                    dataset_name=ds.name,
                    document_uuid=str(seg.document_uuid),
                    document_name=names.get(str(seg.document_uuid), ""),
                    segment_uuid=sid,
                    position=seg.position,
                    content=seg.content,
                    score=score,
                    title_path=list(seg.title_path or []),
                    source_locator=seg.source_locator,
                    document_version=versions.get(str(seg.document_uuid)),
                )
                out[sid] = item
            else:
                item.score = max(item.score, score)
            if d.metadata.get("kind") in CHILD_KINDS:
                item.child_chunks.append(
                    {
                        "content": d.metadata.get("raw", d.page_content),
                        "score": round(score, 6),
                        "kind": d.metadata.get("kind"),
                    }
                )
        await self.release()  # 之后可能还有一轮（自适应多查询要调模型）
        return sorted(out.values(), key=lambda r: r.score, reverse=True)

    async def _recall(
        self,
        ds: Dataset,
        variants: list[tuple[str, str | None]],
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        with_vectors: bool | None = None,
        **labels: Any,
    ) -> list[Document]:
        """一个库：一个表述走原流程（召回 → 重排 → 阈值），多个表述见 _recall_many。

        with_vectors：None = 按这个库的设置判断。
        """
        need = _needs_vectors(cfg) if with_vectors is None else with_vectors
        if len(variants) > 1:
            dsu = str(ds.uuid)
            (docs,) = await self._recall_many(
                [ds], variants, query, {dsu: cfg}, rec, {dsu: conditions}, need_vectors=need,
                **labels,
            )  # fmt: skip
            return docs
        text = variants[0][0] if variants else query
        return await self._candidates(
            ds, text, cfg, rec, conditions=conditions, with_vectors=need, **labels
        )

    def _mmr(
        self, cfg: dict[str, Any], docs: list[Document], rec: RetrievalRecorder, **labels: Any
    ) -> list[Document]:
        """MMR（§7.3）：按「相关性 − 与已选结果的最大相似度」挑，降低近似重复。
        没有向量的候选只看相关性。"""
        if not cfg["mmr_enable"] or len(docs) < 3:
            return docs
        lam = cfg["mmr_lambda"]
        with rec.stage("diversity", method="mmr", mmr_lambda=lam, **labels) as st:
            top = max(float(d.metadata["score"]) for d in docs) or 1.0
            pool = list(docs)
            picked: list[Document] = []
            while pool:
                best, best_v = None, -1e9
                for d in pool:
                    rel = float(d.metadata["score"]) / top
                    sim = max(
                        (
                            cosine(d.vector, p.vector)
                            for p in picked
                            if d.vector is not None and p.vector is not None
                        ),
                        default=0.0,
                    )
                    v = lam * rel - (1 - lam) * sim
                    if v > best_v:
                        best, best_v = d, v
                assert best is not None
                picked.append(best)
                pool.remove(best)
            st.set(picked)
        return picked

    @staticmethod
    def _per_document(
        cfg: dict[str, Any], result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        cap = cfg["max_per_document"]
        if not cap:
            return result
        with rec.stage("diversity", method="per_document", max_per_document=cap, **labels) as st:
            count: dict[str, int] = {}
            out = []
            for r in result:
                n = count.get(r.document_uuid, 0)
                if n < cap:
                    out.append(r)
                    count[r.document_uuid] = n + 1
            st.set(out)
        return out

    @staticmethod
    def _merge_adjacent(
        cfg: dict[str, Any], result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        """同一文档里位置相邻、都命中的分段合并（并到分数高的那个上，正文按位置拼接）。"""
        if not cfg["merge_adjacent"] or len(result) < 2:
            return result
        with rec.stage("diversity", method="merge_adjacent", **labels) as st:
            groups: dict[str, list[RetrievedSegment]] = {}
            for r in result:
                groups.setdefault(r.document_uuid, []).append(r)
            absorbed: set[str] = set()
            for items in groups.values():
                items = sorted(items, key=lambda r: r.position)
                run: list[RetrievedSegment] = []
                for r in [*items, None]:
                    if r is not None and run and r.position == run[-1].position + 1:
                        run.append(r)
                        continue
                    if len(run) > 1:
                        head = max(run, key=lambda x: x.score)
                        head.content = "\n\n".join(x.content for x in run)
                        head.merged_segments = [x.segment_uuid for x in run if x is not head]
                        head.child_chunks = [c for x in run for c in x.child_chunks]
                        head.position, head.position_end = run[0].position, run[-1].position
                        absorbed.update(head.merged_segments)
                    run = [r] if r is not None else []
            out = [r for r in result if r.segment_uuid not in absorbed]
            st.set(out)
        return out

    async def _finish(
        self,
        datasets: dict[str, Dataset],
        docs: list[Document],
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        query: str,
        record_final: bool = True,
        **labels: Any,
    ) -> list[RetrievedSegment]:
        top_k = cfg["top_k"]
        docs = self._mmr(cfg, docs, rec, **labels)
        with rec.stage("assemble", **labels) as st:
            result = await self._assemble(datasets, docs)
            st.set(result)
        result = self._identifier_first(query, result, rec, **labels)
        result = self._per_document(cfg, result, rec, **labels)
        result = self._merge_adjacent(cfg, result, rec, **labels)
        if not record_final:
            return result[:top_k]
        with rec.stage("final", top_k=top_k) as st:
            result = result[:top_k]
            st.set(result)
        return result

    async def retrieve(
        self,
        ds: Dataset,
        query: str,
        cfg: dict[str, Any] | None = None,
        rec: RetrievalRecorder | None = None,
        *,
        plan: QueryPlan | None = None,
        conditions: Any = None,
    ) -> list[RetrievedSegment]:
        rec = rec or RetrievalRecorder()
        cfg = normalize_retrieval_config(cfg if cfg is not None else ds.retrieval_config)
        plan = plan or QueryPlan.plain(query)
        if plan.sub_questions:
            return await self._decomposed([ds], plan, cfg, rec, {str(ds.uuid): conditions})
        docs = await self._recall(ds, plan.variants, plan.query, cfg, rec, conditions=conditions)
        return await self._finish({str(ds.uuid): ds}, docs, cfg, rec, query=plan.query)

    # ------------------------------------------------------------------ 多库

    async def multiple_retrieve(
        self,
        datasets: list[Dataset],
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder | None = None,
        *,
        plan: QueryPlan | None = None,
        conditions: dict[str, Any] | None = None,
    ) -> list[RetrievedSegment]:
        """各库按自己的检索方式召回，再按 cfg（top_k / 阈值 / 重排）统一收口。

        conditions：库 uuid → 该库的附加过滤（元数据字段各库不同）。
        """
        rec = rec or RetrievalRecorder()
        cfg = normalize_retrieval_config(cfg)
        plan = plan or QueryPlan.plain(query)
        conditions = conditions or {}
        if not datasets:
            return []
        if plan.sub_questions:
            return await self._decomposed(datasets, plan, cfg, rec, conditions)
        if len(datasets) == 1:
            ds = datasets[0]
            own = {**normalize_retrieval_config(ds.retrieval_config), **_overrides(cfg)}
            docs = await self._recall(
                ds, plan.variants, plan.query, own, rec, conditions=conditions.get(str(ds.uuid))
            )
            return await self._finish({str(ds.uuid): ds}, docs, own, rec, query=plan.query)
        merged = await self._multi_recall(datasets, plan, cfg, rec, conditions)
        return await self._finish(
            {str(d.uuid): d for d in datasets}, merged, cfg, rec, query=plan.query
        )

    async def _multi_recall(
        self,
        datasets: list[Dataset],
        plan: QueryPlan,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
        **labels: Any,
    ) -> list[Document]:
        owns: dict[str, dict[str, Any]] = {}
        for ds in datasets:
            own = normalize_retrieval_config(ds.retrieval_config)
            own["top_k"] = cfg["top_k"]
            if cfg["score_threshold_enabled"] and not cfg["reranking_enable"]:
                # ★ 门槛按每个库自己的分数、在合并之前判断（知识集方案 §2.1）：各库的向量模型
                #   可能不同，分数尺度不一样，合并之后再用同一条线去卡是不对的
                own["score_threshold_enabled"] = True
                own["score_threshold"] = cfg["score_threshold"]
            owns[str(ds.uuid)] = own
        multi_variant = len(plan.variants) > 1
        # ★ 各库向量模型不同，分数尺度就不同（甲模型的相关结果常在 0.7 以上，乙模型可能只有 0.5）：
        #   直接比分数会让打分偏低的库总排在后面，改按名次合并（知识集方案 §5.2）
        mixed_models = len({(d.embedding_provider, d.embedding_model) for d in datasets}) > 1
        # ★ 库自己用了重排模型：出来的分数是那个模型的相关度。各库都是同一个模型时直接按分数合并
        #   （再按加权分重算就把重排的结果覆盖掉了）；有的用、有的不用或模型不同，分数不可比，按名次
        rerankers = {_model_reranker(o) for o in owns.values()}
        same_reranker = len(rerankers) == 1 and None not in rerankers
        any_reranker = rerankers != {None}
        # ★ 用了关键词 / 混合检索的库，分数各库之间不可比：BM25 跟各库自己的词频统计有关，加权分里
        #   的关键词部分也是在库内归一化的。同一个向量模型时，合并后在全部候选上统一重算一次加权分
        #   （余弦 + 候选集合内的关键词相似度），各库才在同一把尺子上排（多知识集压测 2026-12-15：
        #   查 60 个库时关键词检索前 4 命中只有 46%）。不按名次合并：各库候选互不重叠，名次合并会
        #   退化成按库的顺序轮流取
        rescore = (
            not cfg["reranking_enable"]
            and not any_reranker
            and not mixed_models
            and any(o["search_method"] != "semantic_search" for o in owns.values())
        )
        need_vectors = rescore or cfg["mmr_enable"]
        per_ds = await self._recall_many(
            datasets,
            plan.variants,
            plan.query,
            owns,
            rec,
            conditions,
            need_vectors=need_vectors,
            **labels,
        )
        by_rank = (
            (multi_variant or mixed_models or any_reranker)
            and not cfg["reranking_enable"]
            and not rescore
            and not same_reranker
        )
        with rec.stage("merged", method="rrf" if by_rank else None, **labels) as st:
            if by_rank:
                # 名次分相同时按库的顺序排（rrf 是稳定排序，先出现的库在前）
                merged = rrf(per_ds, key=lambda d: d.metadata["point_id"])
            else:
                merged = [d for docs in per_ds for d in docs]
                if not cfg["reranking_enable"]:
                    merged.sort(key=lambda d: d.metadata["score"], reverse=True)
            st.set(merged)

        if (cfg["reranking_enable"] or rescore) and merged:
            rcfg = cfg if cfg["reranking_enable"] else {**cfg, "reranking_mode": "weighted_score"}
            qvec: list[float] | None = None
            if rcfg["reranking_mode"] == "weighted_score":
                models = {(d.embedding_provider, d.embedding_model) for d in datasets}
                if len(models) > 1:
                    raise Invalid("加权重排要求各知识库使用同一个向量模型；请改用重排模型")
                with rec.stage("embed_query", span_kind="EMBEDDING"):
                    qvec = await self._embedder(datasets[0]).embed_query(plan.query)
            merged = await self._rerank(rcfg, plan.query, merged, qvec, rec, **labels)
            merged = self._threshold(cfg, merged, rec, **labels)
        return merged

    async def _recall_many(
        self,
        datasets: list[Dataset],
        variants: list[tuple[str, str | None]],
        query: str,
        owns: dict[str, dict[str, Any]],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
        *,
        need_vectors: bool,
        **labels: Any,
    ) -> list[list[Document]]:
        """几个库 × 几个表述：向量库召回并发，正文一次查回，再各库按自己的设置重排、过门槛。

        多个表述时各路不重排、不过门槛，每个库内先按表述 RRF 合并，再用原问题重排。

        ★ 原先逐库、逐个表述串行（同一个 AsyncSession 不能并发查询），延迟随库数线性涨：查 60 个库
          1.4 秒（多知识集压测 2026-12-15）。向量库召回不用会话，可以并发；用会话的取正文合成一次。
        ★ 查询向量按向量模型先算好：并发时缓存来不及生效，每个库会各算一遍。
        """
        many = len(variants) > 1
        lanes = [
            _Lane(ds, text, _lane_config(owns[str(ds.uuid)], method, many=many), n)
            for ds in datasets
            for n, (text, method) in enumerate(variants or [(query, None)])
        ]
        qvecs, down = await self._query_vectors(lanes, rec)
        if down:
            # ★ 一个向量模型不可用（如部署在 Colab 上、隧道断了），只跳过要用它的几路，别的照常；
            #   全都用不了才报错（503）
            lanes = [x for x in lanes if not (x.semantic and x.model in down)]
            left = {x.ds.uuid for x in lanes}
            if not left:
                raise next(iter(down.values()))
            skipped = [ds for ds in datasets if ds.uuid not in left]
            for ds in skipped:
                exc = down[(ds.embedding_provider, ds.embedding_model)]
                # 空候选也进漏斗：召回测试里看得到这个库为什么没有结果
                with rec.stage("unavailable", dataset_uuid=str(ds.uuid), reason=exc.message) as st:
                    st.set([])
            logger.warning(
                "%d 个库的向量模型不可用，本次跳过：%s",
                len(skipped),
                "；".join(e.message for e in down.values()),
            )
            datasets = [ds for ds in datasets if ds.uuid in left]
        gate = asyncio.Semaphore(_RECALL_CONCURRENCY)

        async def recall(lane: _Lane) -> tuple[list[Hit], list[float] | None]:
            ds = lane.ds
            async with gate:
                return await self._hits(
                    ds,
                    lane.text,
                    lane.cfg,
                    rec,
                    conditions=conditions.get(str(ds.uuid)),
                    fuse=many,
                    qvec=qvecs.get((lane.model, lane.text)),
                    with_vectors=need_vectors or _needs_vectors(owns[str(ds.uuid)]),
                    **(labels | {"variant": lane.variant} if many else labels),
                )

        # 逐个：向量库按 collection 查，几个库没有合成一次的接口；并发有上限
        found = await asyncio.gather(*(recall(x) for x in lanes))
        contents = await self._point_contents([h for hits, _ in found for h in hits])
        by_ds: dict[UUID, list[tuple[list[Document], list[float] | None]]] = {}
        for lane, (hits, qvec) in zip(lanes, found, strict=True):
            by_ds.setdefault(lane.ds.uuid, []).append((self._docs(hits, contents), qvec))
        out: list[list[Document]] = []
        # 逐个：各库用自己的重排设置和自己的候选，合不成一次重排
        for ds in datasets:
            lists = by_ds[ds.uuid]
            docs, qvec = lists[0]
            if many:
                with rec.stage(
                    "merged", dataset_uuid=str(ds.uuid), method="rrf", variants=len(lists), **labels
                ) as st:
                    docs = rrf([d for d, _ in lists], key=lambda d: d.metadata["point_id"])
                    st.set(docs)
                qvec = qvecs.get(((ds.embedding_provider, ds.embedding_model), query))
            out.append(await self._scored(ds, query, docs, qvec, owns[str(ds.uuid)], rec, **labels))
        return out

    async def _query_vectors(
        self, lanes: Sequence[_Lane], rec: RetrievalRecorder
    ) -> tuple[
        dict[tuple[tuple[str, str], str], list[float]], dict[tuple[str, str], ModelUnavailable]
    ]:
        """→（（向量模型，文本）→ 查询向量，不可用的模型 → 原因）。每个模型只调一次。"""
        wanted: dict[tuple[str, str], tuple[Dataset, dict[str, None]]] = {}
        for lane in lanes:
            if lane.semantic:
                wanted.setdefault(lane.model, (lane.ds, {}))[1][lane.text] = None
        vecs: dict[tuple[tuple[str, str], str], list[float]] = {}
        down: dict[tuple[str, str], ModelUnavailable] = {}
        # 逐个：不同的向量模型，各调各的
        for model, (ds, texts) in wanted.items():
            try:
                with rec.stage("embed_query", span_kind="EMBEDDING"):
                    found = await self._embedder(ds).embed_queries(list(texts))
            except ModelUnavailable as exc:
                down[model] = exc
                continue
            vecs |= {(model, text): vec for text, vec in found.items()}
        return vecs, down

    async def _decomposed(
        self,
        datasets: list[Dataset],
        plan: QueryPlan,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
    ) -> list[RetrievedSegment]:
        """复合问题：每个子问题各走一遍（召回 → 重排 → 组装），结果按子问题分组，再 RRF 合并。"""
        by_uuid = {str(d.uuid): d for d in datasets}
        groups: list[list[RetrievedSegment]] = []
        # 逐个：子问题最多几个，各自重排、组装；同一个数据库会话不能并发
        for n, sub in enumerate(plan.sub_questions):
            sub_plan = QueryPlan.plain(sub)
            if len(datasets) == 1:
                ds = datasets[0]
                own = {**normalize_retrieval_config(ds.retrieval_config), **_overrides(cfg)}
                docs = await self._recall(
                    ds,
                    sub_plan.variants,
                    sub,
                    own,
                    rec,
                    conditions=conditions.get(str(ds.uuid)),
                    branch=n,
                )
            else:
                own = cfg
                docs = await self._multi_recall(datasets, sub_plan, cfg, rec, conditions, branch=n)
            result = await self._finish(
                by_uuid, docs, own, rec, query=sub, record_final=False, branch=n
            )
            groups.append(result)
        # 一个分段可能被几个子问题都命中：归到它排名最靠前的那个子问题
        best: dict[str, tuple[int, int]] = {}
        for n, result in enumerate(groups):
            for rank, r in enumerate(result):
                if r.segment_uuid not in best or rank < best[r.segment_uuid][0]:
                    best[r.segment_uuid] = (rank, n)
        for result in groups:
            for r in result:
                r.sub_question = best[r.segment_uuid][1]
        with rec.stage("merged", method="rrf", sub_questions=len(groups)) as st:
            # 每个子问题的头名都先进来（RRF 同名次同分），保证每个子问题都有依据
            merged = rrf(groups, key=lambda r: r.segment_uuid)
            st.set(merged)
        with rec.stage("final", top_k=cfg["top_k"]) as st:
            result = merged[: cfg["top_k"]]
            st.set(result)
        return result


def _needs_vectors(cfg: dict[str, Any]) -> bool:
    """这样的检索设置要不要候选的稠密向量：加权重排要算余弦，MMR 要算候选之间的相似度。"""
    return cfg["mmr_enable"] or (
        cfg["reranking_enable"] and cfg["reranking_mode"] == "weighted_score"
    )


def _lane_config(own: dict[str, Any], method: str | None, *, many: bool) -> dict[str, Any]:
    """一路召回用的设置。多个表述时先不重排、不过门槛：RRF 合并之后才做。"""
    if not many:
        return own
    return {
        **own,
        "search_method": method or own["search_method"],
        "reranking_enable": False,
        "score_threshold_enabled": False,
    }


@dataclass(frozen=True)
class _Lane:
    """一路召回：一个库、一个表述。"""

    ds: Dataset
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


def _model_reranker(cfg: dict[str, Any]) -> tuple[str, str] | None:
    """这样的检索设置用哪个重排模型（提供方，模型）打最终分；没用重排模型 = None。"""
    if not (cfg["reranking_enable"] and cfg["reranking_mode"] == "reranking_model"):
        return None
    spec = cfg.get("reranking_model") or {}
    return (spec.get("provider") or "fastembed", spec.get("model") or "")


def _overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    """多库配置里覆盖到单库的部分：top_k 与阈值；重排只在显式开启时覆盖。"""
    out = {
        "top_k": cfg["top_k"],
        "score_threshold_enabled": cfg["score_threshold_enabled"],
        "score_threshold": cfg["score_threshold"],
    }
    if cfg["reranking_enable"]:
        out.update(
            reranking_enable=True,
            reranking_mode=cfg["reranking_mode"],
            reranking_model=cfg["reranking_model"],
            weights=cfg["weights"],
        )
    return out


def rrf[T](lists: list[list[T]], *, key: Any, k: int = _RRF_K) -> list[T]:
    """倒数排名融合：score = Σ 1 / (k + 名次)。同一项取第一次出现的对象，分数写回它上面。"""
    scores: dict[Any, float] = {}
    first: dict[Any, T] = {}
    for items in lists:
        for rank, item in enumerate(items, 1):
            kk = key(item)
            scores[kk] = scores.get(kk, 0.0) + 1.0 / (k + rank)
            first.setdefault(kk, item)
    out = sorted(first, key=lambda kk: scores[kk], reverse=True)
    for kk in out:
        item = first[kk]
        if isinstance(item, Document):
            item.metadata["score"] = scores[kk]
        elif isinstance(item, RetrievedSegment | Hit):
            # ★ Hit 也要写回：混合检索融合的就是 Hit，不写回的话后面拿到的还是融合前某一路的原始分
            #   （语义的余弦或全文的 BM25，两种量纲混在一起）
            item.score = scores[kk]
    return [first[kk] for kk in out]
