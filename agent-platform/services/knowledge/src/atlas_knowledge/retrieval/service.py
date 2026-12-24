"""召回测试与多库检索的入口：权限 + 检索 + 记录（同 Dify HitTestingService / DatasetRetrieval）。

每次检索：
    span  knowledge.retrieve（挂在调用方的链路下）→ 各环节子 span（retrieval/recorder.py）
    记录  kb_retrieval 一条（各环节候选，前端画漏斗）+ kb_query_log 每库一条（指回它）
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, NotRequired, TypedDict, cast
from uuid import UUID, uuid4

from atlas_base import iso, utcnow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal
from ..access.permission import DatasetAccess
from ..dataset.events import DatasetDeleted
from ..dataset.fields import FieldDef
from ..dataset.metadata import MetadataSchema
from ..dataset.repository import DatasetRepository
from ..dataset.retrieval_config import RetrievalConfig, RetrievalSettings, RetrievalSettingsOut
from ..db.models import Dataset, IndexVersion, QueryLog, Retrieval, RetrievalSource
from ..db.models import Document as DocRow
from ..errors import Invalid, NotFound
from ..index.index_versions import IndexVersions
from ..runtime import Runtime
from ..segment.repository import SegmentRepository
from ..telemetry import SPAN_KIND, current_trace_id, set_content, tracer
from .assemble import RetrievedSegment, RetrievedSegmentOut
from .filters import RetrievalScope, Scope
from .log import RetrievalLog
from .pipeline import RetrievalService
from .query import QueryPlan, QueryUnderstanding
from .recorder import RetrievalRecorder
from .target import IndexedDataset

__all__ = ["KnowledgeRetrieval", "RetrieveResult", "on_dataset_deleted"]

#: 检索范围和检索设置存在同一列里，用这个名字分开
_SCOPE = "_scope"
_THREAD = re.compile(r"thread:([0-9a-fA-F-]{36})")

_MAX_QUERY = 2000


def _query(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise Invalid("请输入查询内容")
    if len(text) > _MAX_QUERY:
        raise Invalid(f"查询内容不能超过 {_MAX_QUERY} 字")
    return text


async def on_dataset_deleted(session: AsyncSession, rt: Runtime, ev: DatasetDeleted) -> None:
    """删库：删它的检索记录（每库一条）；整次检索记录只查了这一个库的一起删，跨库的留着。"""
    await RetrievalLog(session).purge(ev.dataset.uuid)


class RetrieveResultOut(TypedDict):
    query: str
    records: list[RetrievedSegmentOut]
    elapsed_ms: int
    retrieval_id: str
    trace_id: str | None
    skipped: list[str]
    sub_questions: NotRequired[list[str]]
    query_plan: NotRequired[dict[str, Any]]


@dataclass
class RetrieveResult:
    records: list[RetrievedSegment]
    retrieval_id: str
    trace_id: str | None
    elapsed_ms: int
    #: 查询理解的结果（改写、多查询、子问题、抽取的过滤条件、路由）
    plan: dict[str, Any] | None = None
    sub_questions: list[str] | None = None
    #: 内部调用里权限主体读不到（或已删除）、本次跳过的库 id。不区分两种原因：不暴露库是否存在
    skipped: list[str] = field(default_factory=list)

    def as_dict(self, query: str) -> RetrieveResultOut:
        out: RetrieveResultOut = {
            "query": query,
            "records": [r.as_dict() for r in self.records],
            "elapsed_ms": self.elapsed_ms,
            "retrieval_id": self.retrieval_id,
            "trace_id": self.trace_id,
            "skipped": self.skipped,
        }
        if self.plan:
            out["query_plan"] = self.plan
        if self.sub_questions:
            out["sub_questions"] = self.sub_questions
        return out


#: 候选分段的结局：进了结果；排名靠后被截断；分数不到门槛；组装时分段已经不在；其他环节掉的
type FunnelStatus = Literal["selected", "truncated", "below_threshold", "missing", "dropped"]


class FunnelCell(TypedDict):
    """一个分段在一个环节里：最好名次、分数、命中了几个 point。"""

    rank: int
    score: float
    points: int


class FunnelRow(TypedDict):
    """一个候选分段走过的环节，和它在哪一环掉的。"""

    segment_uuid: str
    #: 检索之后分段被删了：下面和它有关的几项为空
    deleted: bool
    dataset_uuid: str | None
    dataset_name: str | None
    document_uuid: str | None
    document_name: str | None
    position: int | None
    title_path: list[str]
    content: str
    status: FunnelStatus
    #: 掉在第几个环节
    dropped_at: int | None
    final_rank: int | None
    #: 和 stages 一一对应；这个环节里没有它的为空
    cells: list[FunnelCell | None]


@dataclass
class RetrieveOptions:
    """检索请求里的企业级参数（§7）。"""

    #: 对话历史 [{role, content}]：问题含指代时用于改写
    history: list[dict[str, str]] | None = None
    #: 元数据过滤表达式（retrieval/filters.py）
    filter: dict[str, Any] | None = None
    #: 按时间点检索（ISO 8601）
    as_of: datetime | None = None
    include_superseded: bool = False


class FunnelDataset(TypedDict):
    id: str
    name: str | None


class FunnelStage(TypedDict):
    name: str
    dataset_uuid: str | None
    dataset_name: str | None
    elapsed_ms: float | None
    attrs: dict[str, Any]
    count: int


class FunnelScope(TypedDict):
    """这次检索在什么范围里找：元数据过滤、按哪个时间点、含不含历史版本。"""

    filter: dict[str, Any] | None
    as_of: str | None
    include_superseded: bool


class FunnelOut(TypedDict):
    id: str
    query: str
    source: RetrievalSource
    source_ref: str | None
    created_by: str
    created_at: str
    latency_ms: int
    trace_id: str | None
    trace_url: str | None
    config: RetrievalSettingsOut
    #: 早先的检索没有记
    scope: FunnelScope | None
    datasets: list[FunnelDataset]
    stages: list[FunnelStage]
    rows: list[FunnelRow]
    truncated: bool


class KnowledgeRetrieval:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._log = RetrievalLog(session)
        self._settings = rt.settings
        self._svc = RetrievalService(
            session,
            registry=rt.registry,
            vectors=rt.vectors,
            redis=rt.redis,
            query_ttl_s=rt.settings.query_embedding_ttl_s,
        )

    async def _traced(
        self,
        datasets: list[IndexedDataset],
        query: str,
        cfg: dict[str, Any] | None,
        *,
        source: RetrievalSource,
        source_ref: str | None,
        actor: str,
        single: bool,
        opts: RetrieveOptions | None = None,
    ) -> RetrieveResult:
        """开根 span → 查询理解 → 检索 → 落 kb_retrieval 与 kb_query_log。

        datasets：带着要查的索引版本的知识库。调用方已核对过库级权限。
        """
        opts = opts or RetrieveOptions()
        rec = RetrievalRecorder()
        rid = uuid4()
        with tracer().start_as_current_span("knowledge.retrieve") as span:
            span.set_attribute(SPAN_KIND, "RETRIEVER")
            span.set_attribute("knowledge.retrieval_id", str(rid))
            span.set_attribute("knowledge.source", source)
            span.set_attribute("knowledge.dataset_uuids", [str(d.uuid) for d in datasets])
            if source_ref:
                span.set_attribute("knowledge.source_ref", source_ref)
                if m := _THREAD.search(source_ref):
                    span.set_attribute("gen_ai.conversation.id", m.group(1))
                    span.set_attribute("langfuse.session.id", m.group(1))
            if actor:
                span.set_attribute("langfuse.user.id", actor)
            set_content(span, input=query)
            started = time.monotonic()
            if single:
                eff = RetrievalConfig.normalize(
                    cfg if cfg is not None else datasets[0].retrieval_config
                )
            else:
                eff = RetrievalConfig.normalize(cfg or {})
            fields = await MetadataSchema(self._s).fields([d.uuid for d in datasets])
            union: dict[str, FieldDef] = {}
            for fs in fields.values():
                union.update(fs)
            user_filter = RetrievalScope.validate(opts.filter, union)
            await self._svc.release()  # 接下来查询理解（模型）、查询向量、向量库

            all_datasets = datasets

            async def run(plan: QueryPlan) -> list[RetrievedSegment]:
                nonlocal datasets
                datasets = all_datasets
                if plan.datasets:
                    datasets = [d for d in datasets if str(d.uuid) in plan.datasets] or datasets
                conditions = {
                    str(d.uuid): RetrievalScope.of(
                        Scope(
                            as_of=opts.as_of,
                            include_superseded=opts.include_superseded,
                            filter=user_filter,
                            extracted=plan.extracted,
                        ),
                        fields[str(d.uuid)],
                    )
                    for d in datasets
                }
                if single:
                    return await self._svc.retrieve(
                        datasets[0],
                        query,
                        eff,
                        rec,
                        plan=plan,
                        conditions=conditions[str(datasets[0].uuid)],
                    )
                return await self._svc.multiple_retrieve(
                    datasets, query, eff, rec, plan=plan, conditions=conditions
                )

            plan = await self._understand(query, eff, datasets, union, opts, rec, single=single)
            records = await run(plan)
            # 自适应多查询（§7.1）：首轮最高分低于阈值、且这轮没用多个表述 → 生成多个表述再检索一次
            threshold = eff["adaptive_multi_query_threshold"]
            top = records[0].score if records else 0.0
            if (
                threshold
                and top < threshold
                and (self._rt.query_llm or self._rt.llm) is not None
                and len(plan.variants) == 1
                and not plan.sub_questions
            ):
                mark = len(rec.stages)
                retry = await self._understand(
                    query,
                    {**eff, "multi_query": True},
                    all_datasets,
                    union,
                    opts,
                    rec,
                    single=single,
                )
                if len(retry.variants) > 1:
                    # 漏斗只留第二轮（首轮的环节去掉，避免同一分段在两轮里「掉了又回来」）
                    first = [s for s in rec.stages[:mark] if s.name == "query_understanding"]
                    rec.stages = [*first, *rec.stages[mark:]]
                    retry.notes = {**plan.notes, **retry.notes, "adaptive": round(top, 4)}
                    plan = retry
                    records = await run(plan)
            elapsed = int((time.monotonic() - started) * 1000)
            span.set_attribute("knowledge.search_method", eff["search_method"])
            span.set_attribute("knowledge.top_k", eff["top_k"])
            span.set_attribute("knowledge.results", len(records))
            set_content(
                span,
                output=[
                    {
                        "segment": r.segment_uuid,
                        "document": r.document_name,
                        "score": r.score,
                        "title_path": r.title_path,
                        "content": r.content,
                    }
                    for r in records
                ],
            )
            trace_id = current_trace_id()

        self._log.record(
            Retrieval(
                uuid=rid,
                dataset_uuids=[str(d.uuid) for d in datasets],
                query=query,
                source=source,
                source_ref=source_ref,
                created_by=actor,
                config={
                    **eff,
                    _SCOPE: {
                        "filter": user_filter,
                        "as_of": iso(opts.as_of),
                        "include_superseded": opts.include_superseded,
                    },
                },
                stages=rec.dump(),
                results=[{"segment": r.segment_uuid, "score": round(r.score, 6)} for r in records],
                trace_id=trace_id,
                latency_ms=elapsed,
            ),
            [
                QueryLog(
                    dataset_uuid=ds.uuid,
                    query=query[:_MAX_QUERY],
                    source=source,
                    source_ref=source_ref,
                    hits=sum(1 for h in records if h.dataset_uuid == str(ds.uuid)),
                    created_by=actor,
                    retrieval_uuid=rid,
                )
                for ds in datasets
            ],
        )
        return RetrieveResult(
            records,
            str(rid),
            trace_id,
            elapsed,
            plan=plan.notes or None,
            sub_questions=plan.sub_questions or None,
        )

    async def _understand(
        self,
        query: str,
        cfg: dict[str, Any],
        datasets: list[IndexedDataset],
        fields: dict[str, FieldDef],
        opts: RetrieveOptions,
        rec: RetrievalRecorder,
        *,
        single: bool,
    ) -> QueryPlan:
        """阶段 ⓪：查询理解。不需要（或没配 LLM）时直接返回原问题，不进漏斗。"""
        with rec.stage("query_understanding", span_kind="CHAIN") as st:
            plan = await QueryUnderstanding.understand(
                query,
                cfg=cfg,
                llm=self._rt.query_llm or self._rt.llm,
                redis=self._rt.redis,
                history=opts.history,
                fields={k: f for k, f in fields.items() if f.llm_extract},
                datasets=None
                if single
                else [
                    {"id": str(d.uuid), "name": d.name, "description": d.description}
                    for d in datasets
                ],
                timeout_s=self._settings.query_timeout_s,
                breaker=self._rt.query_breaker,
            )
            if plan.notes:
                st.set([], **plan.notes)
        return plan

    async def hit_testing(
        self,
        access: DatasetAccess,
        query: str,
        retrieval_config: dict[str, Any] | None,
        *,
        version: IndexVersion | None = None,
        opts: RetrieveOptions | None = None,
    ) -> RetrieveResultOut:
        query = _query(query)
        if version is not None and version.status != "active":
            if version.status not in ("ready", "retired", "building"):
                raise Invalid(f"版本状态为 {version.status}，不能用于检索")
        else:
            version = await IndexVersions.active(self._s, access.ds.uuid)
        res = await self._traced(
            [IndexedDataset.of(access.ds, version)],
            query,
            retrieval_config,
            source="hit_testing",
            source_ref=None,
            actor=access.p.uid,
            single=True,
            opts=opts,
        )
        return res.as_dict(query)

    async def retrieve(
        self,
        p: Principal | None,
        dataset_uuids: list[UUID],
        query: str,
        retrieval_config: dict[str, Any] | None,
        *,
        source: RetrievalSource,
        source_ref: str | None = None,
        actor: str | None = None,
        auth_uid: str | None = None,
        opts: RetrieveOptions | None = None,
    ) -> RetrieveResult:
        """p 为 None = 内部调用（智能体运行时、会话 Pod 里的 MCP）。

        库级权限按这一轮的 auth-uid 判：以 Agent 为权限时是它的数字员工，
        以人为权限时是使用者本人（内网身份传递 §8）。读不到的库跳过、记进 skipped，由调用方提示；
        没有主体一个库都读不到。actor 只进检索记录（谁在用）。
        """
        query = _query(query)
        if not dataset_uuids:
            raise Invalid("请选择知识库")
        datasets: list[Dataset] = []
        skipped: list[str] = []
        if p is not None:
            accesses = await self._rt.access.datasets(self._s, dataset_uuids, p)
            datasets = [a.ds for a in accesses]
        else:
            wanted = list(dict.fromkeys(dataset_uuids))
            rows = await DatasetRepository(self._s).many(wanted)
            subject = auth_uid or actor
            public = {u for u, d in rows.items() if d.visibility == "public"}
            ok = await self._rt.access.readable(subject, [u for u in wanted if u in rows], public)
            datasets = [rows[u] for u in wanted if u in ok]
            skipped = [str(u) for u in wanted if u not in ok]
            if not datasets or subject is None:
                return RetrieveResult(
                    records=[], retrieval_id="", trace_id=None, elapsed_ms=0, skipped=skipped
                )
        actives = await IndexVersions.active_of(self._s, [d.uuid for d in datasets])
        res = await self._traced(
            [IndexedDataset.of(d, actives[d.uuid]) for d in datasets],
            query,
            retrieval_config,
            source=source,
            source_ref=source_ref,
            actor=actor or (p.uid if p else "system"),
            single=False,
            opts=opts,
        )
        res.skipped = skipped
        return res

    async def queries(self, access: DatasetAccess, *, page: int, limit: int) -> list[QueryLog]:
        return await self._log.queries(access.ds.uuid, page=page, limit=limit)

    async def hit_counts(self, dataset_uuid: UUID, segment_uuids: list[UUID]) -> dict[str, int]:
        """分段被检索命中（进了最终结果）几次：从检索记录汇总，不在分段上计数。

        ★ 重新入库、编辑分段都不清零；检索过程记录（k0003）之前的命中不计。
        """
        return await self._log.hit_counts(dataset_uuid, segment_uuids)

    async def citations(self, doc: DocRow, *, days: int) -> int:
        """文档被引用几次：它的分段进了最终结果的检索有几次（一次检索命中它几段也算一次）。

        ★ 召回测试不算：那是管理员在调试，不是有人在用。days > 0 时只数最近这几天的
          （检索记录也只留这么久，retention.retrieval_log_days）。
        """
        since = utcnow() - timedelta(days=days) if days > 0 else None
        return await self._log.citations(doc.dataset_uuid, doc.uuid, since=since)

    async def get(self, p: Principal, retrieval_id: UUID) -> Retrieval:
        """检索记录：须能读其中每个库（跨库检索的记录，少一个库的权限也不给看）。"""
        row = await self._log.get(retrieval_id)
        if row is None:
            raise NotFound("检索记录不存在")
        # 已删的库不在结果里：剩下的库能读就给看
        left = await self._rt.access.accesses(self._s, [UUID(u) for u in row.dataset_uuids], p)
        if not all(a.can_read for a in left.values()):  # 库还在但读不了
            raise NotFound("知识库不存在")
        if not left and row.created_by != p.uid:
            raise NotFound("检索记录不存在")
        return row

    async def funnel(self, row: Retrieval) -> FunnelOut:
        """分段 × 环节的矩阵：每个候选分段在各环节的名次与分数，以及它在哪一环掉的。"""
        stages = row.stages or []
        seg_ids: dict[str, None] = {}
        for st in stages:
            for it in st["items"]:
                if it.get("segment"):
                    seg_ids.setdefault(it["segment"])
        uuids = [UUID(s) for s in list(seg_ids)[:_FUNNEL_MAX]]
        segs = {str(s.uuid): s for s in (await SegmentRepository(self._s).many(uuids)).values()}
        doc_names: dict[UUID, str] = dict(
            (
                await self._s.execute(
                    select(DocRow.uuid, DocRow.name).where(
                        DocRow.uuid.in_({s.document_uuid for s in segs.values()})
                    )
                )
            )
            .tuples()
            .all()
        )
        found = await DatasetRepository(self._s).many([UUID(u) for u in row.dataset_uuids])
        ds_names = {u: d.name for u, d in found.items()}

        # 每个环节里，分段的最好名次 / 分数 / 命中的 point 数（父子分段时一个分段可能有多个子块）。
        # 新记录每个分段一条、带 rank / points；旧记录逐个 point 存，按位置算
        cells: list[dict[str, FunnelCell]] = []
        for st in stages:
            best: dict[str, FunnelCell] = {}
            for pos, it in enumerate(st["items"], 1):
                sid = it.get("segment")
                if not sid:
                    continue
                cur = best.get(sid)
                if cur is None:
                    best[sid] = {
                        "rank": it.get("rank", pos),
                        "score": it["score"],
                        "points": it.get("points", 1),
                    }
                else:
                    cur["points"] += it.get("points", 1)
            cells.append(best)

        rows: list[FunnelRow] = []
        for sid in uuids:
            key = str(sid)
            seg = segs.get(key)
            ds_uuid = str(seg.dataset_uuid) if seg else _segment_dataset(stages, key)
            # 这个分段走过的环节：本库的环节 + 跨库环节；并行的召回（两路、多个表述）不算「掉」；
            # 子问题（branch）的环节只算它出现过的那几个分支
            branches = {
                (st.get("attrs") or {}).get("branch")
                for i, st in enumerate(stages)
                if key in cells[i]
            }
            path = [
                i
                for i, st in enumerate(stages)
                if st.get("dataset_uuid") in (None, ds_uuid)
                and (st.get("attrs") or {}).get("branch") in (None, *branches)
            ]
            seen = False
            dropped_at: int | None = None
            for i in path:
                present = key in cells[i]
                parallel = stages[i]["name"] in _PARALLEL or "variant" in (
                    stages[i].get("attrs") or {}
                )
                if present:
                    seen = True
                elif seen and not parallel:
                    dropped_at = i
                    break
            final_rank = next(
                (
                    cells[i][key]["rank"]
                    for i in reversed(path)
                    if stages[i]["name"] == "final" and key in cells[i]
                ),
                None,
            )
            status: FunnelStatus
            if final_rank is not None:
                status = "selected"
            elif dropped_at is None:
                status = "dropped"
            else:
                status = _DROP_STATUS.get(stages[dropped_at]["name"], "dropped")
            rows.append(
                {
                    "segment_uuid": key,
                    "deleted": seg is None,
                    "dataset_uuid": ds_uuid,
                    "dataset_name": ds_names.get(UUID(ds_uuid)) if ds_uuid else None,
                    "document_uuid": str(seg.document_uuid) if seg else None,
                    "document_name": doc_names.get(seg.document_uuid) if seg else None,
                    "position": seg.position if seg else None,
                    "title_path": list(seg.title_path or []) if seg else [],
                    "content": (seg.content[:_PREVIEW] if seg else ""),
                    "status": status,
                    "dropped_at": dropped_at,
                    "final_rank": final_rank,
                    "cells": [cells[i].get(key) for i in range(len(stages))],
                }
            )

        def _order(r: FunnelRow) -> tuple[int, int, float]:
            if r["final_rank"] is not None:
                return (0, r["final_rank"], 0.0)
            reached = r["dropped_at"] if r["dropped_at"] is not None else 0
            first = next((c for c in r["cells"] if c), None)
            return (1, -reached, -(first["score"] if first else 0.0))

        rows.sort(key=_order)
        tpl = self._settings.trace_url_template
        return {
            "id": str(row.uuid),
            "query": row.query,
            "source": row.source,
            "source_ref": row.source_ref,
            "created_by": row.created_by,
            "created_at": iso(row.created_at),
            "latency_ms": row.latency_ms,
            "trace_id": row.trace_id,
            "trace_url": tpl.replace("{trace_id}", row.trace_id) if tpl and row.trace_id else None,
            "config": cast(RetrievalSettings, {k: v for k, v in row.config.items() if k != _SCOPE}),
            "scope": row.config.get(_SCOPE),
            "datasets": [{"id": u, "name": ds_names.get(UUID(u))} for u in row.dataset_uuids],
            "stages": [
                {
                    "name": st["name"],
                    "dataset_uuid": st.get("dataset_uuid"),
                    "dataset_name": (
                        ds_names.get(UUID(st["dataset_uuid"])) if st.get("dataset_uuid") else None
                    ),
                    "elapsed_ms": st.get("elapsed_ms"),
                    "attrs": st.get("attrs") or {},
                    "count": st.get("count", len(st["items"])),
                }
                for st in stages
            ],
            "rows": rows,
            "truncated": len(seg_ids) > _FUNNEL_MAX,
        }


#: 并行的召回环节：一个分段只在其中一路出现是正常的，不算「掉」
_PARALLEL = {"semantic", "full_text"}
#: 掉在哪个环节 → 状态
_DROP_STATUS: dict[str, FunnelStatus] = {
    "threshold": "below_threshold",
    "final": "truncated",
    "assemble": "missing",
}
_FUNNEL_MAX = 200
_PREVIEW = 300


def _segment_dataset(stages: list[dict[str, Any]], segment: str) -> str | None:
    for st in stages:
        if st.get("dataset_uuid") and any(it.get("segment") == segment for it in st["items"]):
            return st["dataset_uuid"]
    return None
