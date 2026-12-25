from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..dataset.retrieval_config import RetrievalConfig
from ..errors import Invalid
from ..index.vdb import Hit, VectorFactory
from ..models.embedding import ModelHub
from ..ragdoc import Document
from .assemble import ResultAssembler, RetrievedSegment
from .query import QueryPlan
from .ranking import Ranking
from .recall import HybridRecall, Lane
from .recorder import RetrievalRecorder
from .target import IndexedDataset

__all__ = [
    "RetrievalService",
]

logger = logging.getLogger(__name__)

_RECALL_CONCURRENCY = 8


class RetrievalService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: ModelHub,
        vectors: VectorFactory,
        redis: Any = None,
        query_ttl_s: int = 600,
    ) -> None:
        self._recaller = HybridRecall(
            session, registry=registry, vectors=vectors, redis=redis, query_ttl_s=query_ttl_s
        )
        self._ranking = Ranking(registry)
        self._assembler = ResultAssembler(session)

    async def release(self) -> None:
        await self._recaller.release()

    async def retrieve(
        self,
        ds: IndexedDataset,
        query: str,
        cfg: dict[str, Any] | None = None,
        rec: RetrievalRecorder | None = None,
        *,
        plan: QueryPlan | None = None,
        conditions: Any = None,
    ) -> list[RetrievedSegment]:
        rec = rec or RetrievalRecorder()
        cfg = RetrievalConfig.normalize(cfg if cfg is not None else ds.retrieval_config)
        plan = plan or QueryPlan.plain(query)
        if plan.sub_questions:
            return await self._decomposed([ds], plan, cfg, rec, {str(ds.uuid): conditions})
        docs = await self._recall(ds, plan.variants, plan.query, cfg, rec, conditions=conditions)
        return await self._assembler.assemble({str(ds.uuid): ds}, docs, cfg, rec, query=plan.query)

    async def multiple_retrieve(
        self,
        datasets: list[IndexedDataset],
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder | None = None,
        *,
        plan: QueryPlan | None = None,
        conditions: dict[str, Any] | None = None,
    ) -> list[RetrievedSegment]:
        rec = rec or RetrievalRecorder()
        cfg = RetrievalConfig.normalize(cfg)
        plan = plan or QueryPlan.plain(query)
        conditions = conditions or {}
        if not datasets:
            return []
        if plan.sub_questions:
            return await self._decomposed(datasets, plan, cfg, rec, conditions)
        if len(datasets) == 1:
            ds = datasets[0]
            own = {**RetrievalConfig.normalize(ds.retrieval_config), **_overrides(cfg)}
            docs = await self._recall(
                ds, plan.variants, plan.query, own, rec, conditions=conditions.get(str(ds.uuid))
            )
            return await self._assembler.assemble(
                {str(ds.uuid): ds}, docs, own, rec, query=plan.query
            )
        merged = await self._multi_recall(datasets, plan, cfg, rec, conditions)
        return await self._assembler.assemble(
            {str(d.uuid): d for d in datasets}, merged, cfg, rec, query=plan.query
        )

    async def _recall(
        self,
        ds: IndexedDataset,
        variants: list[tuple[str, str | None]],
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        with_vectors: bool | None = None,
        **labels: Any,
    ) -> list[Document]:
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

    async def _candidates(
        self,
        ds: IndexedDataset,
        query: str,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        conditions: Any = None,
        fuse: bool = False,
        with_vectors: bool | None = None,
        **labels: Any,
    ) -> list[Document]:
        if with_vectors is None:
            with_vectors = _needs_vectors(cfg)
        hits, qvec = await self._recaller.recall(
            ds,
            query,
            cfg,
            rec,
            conditions=conditions,
            fuse=fuse,
            with_vectors=with_vectors,
            **labels,
        )
        docs = self._recaller.documents(hits, await self._recaller.contents(hits))
        return await self._scored(ds, query, docs, qvec, cfg, rec, **labels)

    async def _scored(
        self,
        ds: IndexedDataset,
        query: str,
        docs: list[Document],
        qvec: list[float] | None,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        **labels: Any,
    ) -> list[Document]:
        if not (cfg["reranking_enable"] and docs):
            return docs
        dsu = str(ds.uuid)
        if cfg["reranking_mode"] == "weighted_score" and qvec is None:
            with rec.stage("embed_query", dataset_uuid=dsu, span_kind="EMBEDDING"):
                qvec = await self._recaller.embedder(ds).embed_query(query)
        docs = await self._ranking.rerank(cfg, query, docs, qvec, rec, dataset_uuid=dsu, **labels)
        return self._ranking.threshold(cfg, docs, rec, dataset_uuid=dsu, **labels)

    async def _multi_recall(
        self,
        datasets: list[IndexedDataset],
        plan: QueryPlan,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
        **labels: Any,
    ) -> list[Document]:
        owns: dict[str, dict[str, Any]] = {}
        for ds in datasets:
            own = RetrievalConfig.normalize(ds.retrieval_config)
            own["top_k"] = cfg["top_k"]
            if cfg["score_threshold_enabled"] and not cfg["reranking_enable"]:
                own["score_threshold_enabled"] = True
                own["score_threshold"] = cfg["score_threshold"]
            owns[str(ds.uuid)] = own
        multi_variant = len(plan.variants) > 1
        mixed_models = len({(d.embedding_provider, d.embedding_model) for d in datasets}) > 1
        rerankers = {_model_reranker(o) for o in owns.values()}
        same_reranker = len(rerankers) == 1 and None not in rerankers
        any_reranker = rerankers != {None}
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
                merged = Ranking.fuse(per_ds, key=lambda d: d.metadata["point_id"])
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
                    qvec = await self._recaller.embedder(datasets[0]).embed_query(plan.query)
            merged = await self._ranking.rerank(rcfg, plan.query, merged, qvec, rec, **labels)
            merged = self._ranking.threshold(cfg, merged, rec, **labels)
        return merged

    async def _recall_many(
        self,
        datasets: list[IndexedDataset],
        variants: list[tuple[str, str | None]],
        query: str,
        owns: dict[str, dict[str, Any]],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
        *,
        need_vectors: bool,
        **labels: Any,
    ) -> list[list[Document]]:
        many = len(variants) > 1
        lanes = [
            Lane(ds, text, _lane_config(owns[str(ds.uuid)], method, many=many), n)
            for ds in datasets
            for n, (text, method) in enumerate(variants or [(query, None)])
        ]
        qvecs, down = await self._recaller.query_vectors(lanes, rec)
        if down:
            lanes = [x for x in lanes if not (x.semantic and x.model in down)]
            left = {x.ds.uuid for x in lanes}
            if not left:
                raise next(iter(down.values()))
            skipped = [ds for ds in datasets if ds.uuid not in left]
            for ds in skipped:
                exc = down[(ds.embedding_provider, ds.embedding_model)]
                with rec.stage("unavailable", dataset_uuid=str(ds.uuid), reason=exc.message) as st:
                    st.set([])
            logger.warning(
                "%d 个库的向量模型不可用，本次跳过：%s",
                len(skipped),
                "；".join(e.message for e in down.values()),
            )
            datasets = [ds for ds in datasets if ds.uuid in left]
        gate = asyncio.Semaphore(_RECALL_CONCURRENCY)
        batch = self._recaller.batch()

        async def recall(lane: Lane) -> tuple[list[Hit], list[float] | None]:
            ds = lane.ds
            shared = ds.place.partition is not None
            async with contextlib.nullcontext() if shared else gate:
                return await self._recaller.recall(
                    ds,
                    lane.text,
                    lane.cfg,
                    rec,
                    conditions=conditions.get(str(ds.uuid)),
                    fuse=many,
                    qvec=qvecs.get((lane.model, lane.text)),
                    with_vectors=need_vectors or _needs_vectors(owns[str(ds.uuid)]),
                    batch=batch if shared else None,
                    **(labels | {"variant": lane.variant} if many else labels),
                )

        # 逐个：同一张共用表里的几路由 batch 合成一次请求；自己一张表的没法合，并发有上限
        found = await asyncio.gather(*(recall(x) for x in lanes))
        contents = await self._recaller.contents([h for hits, _ in found for h in hits])
        by_ds: dict[UUID, list[tuple[list[Document], list[float] | None]]] = {}
        for lane, (hits, qvec) in zip(lanes, found, strict=True):
            by_ds.setdefault(lane.ds.uuid, []).append(
                (self._recaller.documents(hits, contents), qvec)
            )
        out: list[list[Document]] = []
        # 逐个：各库用自己的重排设置和自己的候选，合不成一次重排
        for ds in datasets:
            lists = by_ds[ds.uuid]
            docs, qvec = lists[0]
            if many:
                with rec.stage(
                    "merged", dataset_uuid=str(ds.uuid), method="rrf", variants=len(lists), **labels
                ) as st:
                    docs = Ranking.fuse([d for d, _ in lists], key=lambda d: d.metadata["point_id"])
                    st.set(docs)
                qvec = qvecs.get(((ds.embedding_provider, ds.embedding_model), query))
            out.append(await self._scored(ds, query, docs, qvec, owns[str(ds.uuid)], rec, **labels))
        return out

    async def _decomposed(
        self,
        datasets: list[IndexedDataset],
        plan: QueryPlan,
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        conditions: dict[str, Any],
    ) -> list[RetrievedSegment]:
        by_uuid = {str(d.uuid): d for d in datasets}
        groups: list[list[RetrievedSegment]] = []
        # 逐个：子问题最多几个，各自重排、组装；同一个数据库会话不能并发
        for n, sub in enumerate(plan.sub_questions):
            sub_plan = QueryPlan.plain(sub)
            if len(datasets) == 1:
                ds = datasets[0]
                own = {**RetrievalConfig.normalize(ds.retrieval_config), **_overrides(cfg)}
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
            result = await self._assembler.assemble(
                by_uuid, docs, own, rec, query=sub, record_final=False, branch=n
            )
            groups.append(result)
        best: dict[str, tuple[int, int]] = {}
        for n, result in enumerate(groups):
            for rank, r in enumerate(result):
                if r.segment_uuid not in best or rank < best[r.segment_uuid][0]:
                    best[r.segment_uuid] = (rank, n)
        for result in groups:
            for r in result:
                r.sub_question = best[r.segment_uuid][1]
        with rec.stage("merged", method="rrf", sub_questions=len(groups)) as st:
            merged = Ranking.fuse(groups, key=lambda r: r.segment_uuid)
            st.set(merged)
        with rec.stage("final", top_k=cfg["top_k"]) as st:
            result = merged[: cfg["top_k"]]
            st.set(result)
        return result


def _needs_vectors(cfg: dict[str, Any]) -> bool:
    return cfg["mmr_enable"] or (
        cfg["reranking_enable"] and cfg["reranking_mode"] == "weighted_score"
    )


def _lane_config(own: dict[str, Any], method: str | None, *, many: bool) -> dict[str, Any]:
    if not many:
        return own
    return {
        **own,
        "search_method": method or own["search_method"],
        "reranking_enable": False,
        "score_threshold_enabled": False,
    }


def _model_reranker(cfg: dict[str, Any]) -> tuple[str, str] | None:
    if not (cfg["reranking_enable"] and cfg["reranking_mode"] == "reranking_model"):
        return None
    spec = cfg.get("reranking_model") or {}
    return (spec.get("provider") or "fastembed", spec.get("model") or "")


def _overrides(cfg: dict[str, Any]) -> dict[str, Any]:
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
