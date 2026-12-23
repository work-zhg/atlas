"""合并、重排、过门槛。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..errors import Invalid, ModelUnavailable
from ..index.vdb import Hit
from ..models.embedding import ModelHub
from ..ragdoc import Document
from .assemble import RetrievedSegment
from .recorder import RetrievalRecorder
from .rerank import model_rerank, weight_rerank

__all__ = ["Ranking"]

logger = logging.getLogger(__name__)

_RRF_K = 60


class Ranking:
    def __init__(self, registry: ModelHub) -> None:
        self._registry = registry

    @staticmethod
    def fuse[T](lists: list[list[T]], *, key: Any, k: int = _RRF_K) -> list[T]:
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
                # ★ Hit 也要写回：混合检索融合的就是 Hit，不写回后面拿到的还是融合前某一路的原始分
                #   （语义的余弦或全文的 BM25，两种量纲混在一起）
                item.score = scores[kk]
        return [first[kk] for kk in out]

    async def rerank(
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
    def threshold(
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
