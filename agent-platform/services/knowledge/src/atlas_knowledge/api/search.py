from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from ..access.auth import Principal, verified_tenant
from ..dataset.cards import DatasetCard, dataset_cards
from ..dataset.datasets import DatasetService
from ..dataset.repository import DatasetRepository
from ..dataset.sets import KnowledgeSetService, ReadableSet
from ..errors import Invalid
from ..i18n import t
from ..index.index_versions import IndexVersions
from ..retrieval.service import FunnelOut, KnowledgeRetrieval, RetrieveOptions, RetrieveResultOut
from .deps import PrincipalDep, RuntimeDep, SessionDep
from .serializers import QueryOut, query_out

__all__ = ["base_labels", "router"]

router = APIRouter(prefix="/v1", dependencies=[Depends(verified_tenant)])

MAX_PICK = 5

Page = Annotated[int, Query(ge=1)]
Limit = Annotated[int, Query(ge=1, le=100)]


def base_labels(cards: list[DatasetCard]) -> dict[str, str]:
    counts: dict[str, int] = {}
    for c in cards:
        counts[c["name"]] = counts.get(c["name"], 0) + 1
    return {
        (c["name"] if counts[c["name"]] == 1 else f"{c['name']}（{c['id'][:6]}）"): c["id"]
        for c in cards
    }


class ScopeBody(BaseModel):
    history: list[dict[str, str]] | None = Field(default=None, max_length=50)
    filter: dict[str, Any] | None = None
    as_of: datetime | None = None
    include_superseded: bool = False

    def options(self) -> RetrieveOptions:
        return RetrieveOptions(
            history=self.history,
            filter=self.filter,
            as_of=self.as_of,
            include_superseded=self.include_superseded,
        )


class RetrieveBody(ScopeBody):
    """按库（dataset_ids）或按名称（knowledge_set、knowledge_bases），二选一。"""

    dataset_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=200)
    knowledge_set: str | None = None
    knowledge_bases: list[str] | None = Field(default=None, max_length=MAX_PICK)
    query: str
    retrieval_config: dict[str, Any] | None = None
    source: Literal["api", "agent", "mcp"] = "api"
    source_ref: str | None = None


async def _by_name(
    svc: KnowledgeSetService, p: Principal, body: RetrieveBody
) -> tuple[list[UUID], dict[str, Any]]:
    sets = await svc.readable(p, None)
    if not sets:
        raise Invalid(t("search.noCollection"))
    names = "、".join(s["name"] for s in sets)
    wanted = (body.knowledge_set or "").strip()
    if not wanted:
        if len(sets) != 1:
            raise Invalid(t("search.chooseCollection", names=names))
        picked = sets[0]
    else:
        found = next((s for s in sets if s["name"] == wanted), None)
        if found is None:
            raise Invalid(t("search.unknownCollection", name=wanted, names=names))
        picked = found
    named = base_labels(picked["datasets"])
    ids = list(named.values())
    if body.knowledge_bases:
        unknown = [b for b in body.knowledge_bases if b not in named]
        if unknown:
            raise Invalid(t("search.notInCollection", name=picked["name"], missing=list(unknown)))
        ids = [named[b] for b in dict.fromkeys(body.knowledge_bases)]
    cfg = {"top_k": picked["top_k"], **(body.retrieval_config or {})}
    return [UUID(i) for i in ids], cfg


@router.post("/retrieve")
async def retrieve(
    body: RetrieveBody, request: Request, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> RetrieveResultOut:
    if body.dataset_ids is not None:
        if body.knowledge_set is not None or body.knowledge_bases:
            raise Invalid(t("search.eitherWay"))
        ids, cfg = list(body.dataset_ids), body.retrieval_config
    else:
        ids, cfg = await _by_name(KnowledgeSetService(session, rt), p, body)
    thread = (request.headers.get("x-thread-id") or "").strip()
    res = await KnowledgeRetrieval(session, rt).retrieve(
        None,
        ids,
        body.query,
        cfg,
        source=body.source,
        source_ref=body.source_ref or (f"thread:{thread}" if thread else None),
        actor=p.uid,
        auth_uid=p.auth_uid,
        opts=body.options(),
    )
    return res.as_dict(body.query)


class ReadableSetsBody(BaseModel):
    set_ids: list[UUID] | None = Field(default=None, max_length=50)
    name: str | None = None


class ReadableSetsOut(TypedDict):
    data: list[ReadableSet]


@router.post("/knowledge-sets/readable")
async def readable_sets(
    body: ReadableSetsBody, p: PrincipalDep, session: SessionDep, rt: RuntimeDep
) -> ReadableSetsOut:
    """auth-uid 能用的知识集（一个能读的库都没有的不返回），每个带上其中能读的库的名片：
    Atlas 编辑智能体时列可选的、运行时展开智能体选的；MCP 网关的列库工具。"""
    sets = await KnowledgeSetService(session, rt).readable(p, body.set_ids)
    wanted = (body.name or "").strip()
    if wanted:
        sets = [s for s in sets if s["name"] == wanted]
    return {"data": sets}


class ReadableBody(BaseModel):
    dataset_ids: list[UUID] | None = None


class ReadableDatasetsOut(TypedDict):
    data: list[DatasetCard]


@router.post("/datasets/readable")
async def readable(
    body: ReadableBody, p: PrincipalDep, session: SessionDep, rt: RuntimeDep
) -> ReadableDatasetsOut:
    """auth-uid 能读的库（≥ READ）：名称、介绍、文档数、最近入库时间。"""
    visible = (await rt.access.visible(p)).clause
    rows = await DatasetRepository(session).visible(visible, uuids=body.dataset_ids)
    return {"data": await dataset_cards(session, rows)}


class HitTestingBody(ScopeBody):
    query: str
    retrieval_config: dict[str, Any] | None = None
    index_version_id: UUID | None = None


@router.post("/datasets/{dataset_id}/hit-testing")
async def hit_testing(
    dataset_id: UUID, body: HitTestingBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> RetrieveResultOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    version = None
    if body.index_version_id is not None:
        version = await IndexVersions(session, rt).get(access.ds, body.index_version_id)
    return await KnowledgeRetrieval(session, rt).hit_testing(
        access, body.query, body.retrieval_config, version=version, opts=body.options()
    )


class QueryPageOut(TypedDict):
    data: list[QueryOut]
    page: int
    limit: int


@router.get("/datasets/{dataset_id}/queries")
async def list_queries(
    dataset_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    page: Page = 1,
    limit: Limit = 20,
) -> QueryPageOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    rows = await KnowledgeRetrieval(session, rt).queries(access, page=page, limit=limit)
    return {"data": [query_out(q) for q in rows], "page": page, "limit": limit}


@router.get("/retrievals/{retrieval_id}")
async def get_retrieval(
    retrieval_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> FunnelOut:
    """一次检索的过程：各环节候选的漏斗（排查「为什么没检索到 / 为什么排在后面」）。"""
    svc = KnowledgeRetrieval(session, rt)
    return await svc.funnel(await svc.get(p, retrieval_id))
