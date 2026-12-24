"""检索（参考 Dify datasource/retrieval_service.py 与 retrieval/dataset_retrieval.py）。

单库 RetrievalService.retrieve（召回 recall.py · 合并重排 ranking.py · 组装 assemble.py）：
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

#: 多库检索时同时查几个还在用自己的表的库（每次请求）。共用表里的合成批量请求，不受它限制
_RECALL_CONCURRENCY = 8


class RetrievalService:
    """一次检索的编排：召回（HybridRecall）→ 合并重排（Ranking）→ 组装（ResultAssembler）。"""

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
        """见 HybridRecall.release。"""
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
        """各库按自己的检索方式召回，再按 cfg（top_k / 阈值 / 重排）统一收口。

        conditions：库 uuid → 该库的附加过滤（元数据字段各库不同）。
        """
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
        """单库召回候选（point 级）：召回 → 取正文 → 重排 → 阈值。

        with_vectors：None = 按这个库的设置判断要不要（_needs_vectors）。
        """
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
        """库内重排 + 分数阈值（按这个库自己的检索设置）。"""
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
        """几个库 × 几个表述：向量库召回并发，正文一次查回，再各库按自己的设置重排、过门槛。

        多个表述时各路不重排、不过门槛，每个库内先按表述 RRF 合并，再用原问题重排。

        ★ 原先逐库、逐个表述串行（同一个 AsyncSession 不能并发查询），延迟随库数线性涨：查 60 个库
          1.4 秒（多知识集压测 2026-12-15）。向量库召回不用会话，可以并发；用会话的取正文合成一次。
        ★ 查询向量按向量模型先算好：并发时缓存来不及生效，每个库会各算一遍。
        """
        many = len(variants) > 1
        lanes = [
            Lane(ds, text, _lane_config(owns[str(ds.uuid)], method, many=many), n)
            for ds in datasets
            for n, (text, method) in enumerate(variants or [(query, None)])
        ]
        qvecs, down = await self._recaller.query_vectors(lanes, rec)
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
        """复合问题：每个子问题各走一遍（召回 → 重排 → 组装），结果按子问题分组，再 RRF 合并。"""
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
            merged = Ranking.fuse(groups, key=lambda r: r.segment_uuid)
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
