from __future__ import annotations

import json
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from ..access.authz import verified_tenant
from ..access.control import Grant
from ..access.identity import Caller
from ..content.service import EntryChainOut
from ..content.values import (
    EntryFilter,
    EntryOut,
    SplitGroup,
    SplitPlan,
    TopicChangeOut,
    TopicOut,
    WriteRequest,
    WriteResult,
    entry_view,
    topic_view,
)
from ..errors import Invalid
from ..i18n import t
from ..revision.log import RevisionFilter, RevisionOut, revision_view
from .deps import AccessDep, ContentDep, OwnerGrant, ReadGrant, RevisionDep, WriteGrant
from .schemas import (
    MoveIn,
    RegisterIn,
    RestoreIn,
    SplitIn,
    TopicCreate,
    TopicPatch,
    TopicsLoadIn,
    UndoIn,
    WriteIn,
)

router = APIRouter(
    prefix="/v1/scopes/{scope}", tags=["instances"], dependencies=[Depends(verified_tenant)]
)

_BASE = "/instances/{key}"


class InstanceOut(TypedDict):
    scope: str
    key: dict[str, str]
    id: str | None
    version: int


def _instance_view(grant: Grant) -> InstanceOut:
    inst = grant.instance
    return {
        "scope": grant.scope.code,
        "key": grant.key.values,
        "id": str(inst.uuid) if inst else None,
        "version": inst.version_seq if inst else 0,
    }


class InstanceRow(TypedDict):
    key: dict[str, str]
    id: str
    version: int
    registered: bool


class InstancesOut(TypedDict):
    data: list[InstanceRow]


@router.get("/instances")
async def list_instances(
    scope: str, request: Request, access: AccessDep, limit: int = Query(200, le=500)
) -> InstancesOut:
    """按部分关联主键列实例（例如删除某个用户的全部数据前，列出 uid=… 的全部实例）。

    打开数据权限开关的作用域只列出调用用户至少能读的。
    """
    rows = await access.visible(
        scope, dict(request.query_params), Caller.from_headers(request.headers), limit=limit
    )
    return {
        "data": [
            {
                "key": r.key,
                "id": str(r.uuid),
                "version": r.version_seq,
                "registered": r.uc_registered,
            }
            for r in rows
        ]
    }


class RegisterOut(TypedDict):
    scope: str
    key: dict[str, str]
    id: str
    check_permission: bool
    registered: bool
    owner_written: bool


@router.post(_BASE + "/register")
async def register(scope: str, key: str, body: RegisterIn, access: AccessDep) -> RegisterOut:
    """登记实例归属（§3.7）。幂等：已登记的直接返回；开关关闭的作用域只建实例，不碰用户中心。"""
    done = await access.register(scope, key, body.owner_uid)
    return {
        "scope": done.scope.code,
        "key": done.key.values,
        "id": str(done.instance.uuid),
        "check_permission": done.scope.check_permission,
        "registered": done.instance.uc_registered,
        "owner_written": done.owner_written,
    }


@router.delete(_BASE, status_code=204)
async def purge_instance(grant: OwnerGrant, access: AccessDep, revisions: RevisionDep) -> Response:
    """彻底删除整个实例。打开开关的作用域先清用户中心里的授权（失败则整体不删，稍后重试）。"""
    inst = await access.lock_existing(grant)
    if inst is not None:
        await access.release(grant)
        await revisions.purge_instance(inst)
    return Response(status_code=204)


class CatalogOut(InstanceOut):
    topics: list[TopicOut]


@router.get(_BASE + "/topics")
async def catalog(grant: ReadGrant, content: ContentDep) -> CatalogOut:
    """主题目录：每个主题的编码、描述、扩展属性、当前大小、版本号。"""
    topics = await content.catalog(grant.instance)
    return {**_instance_view(grant), "topics": [topic_view(t) for t in topics]}


@router.post(_BASE + "/topics", status_code=201)
async def create_topic(
    grant: WriteGrant, access: AccessDep, content: ContentDep, body: TopicCreate
) -> TopicOut:
    inst = await access.lock(grant)
    topic = await content.create_topic(inst, body.code, body.description, body.attrs)
    return topic_view(topic)


class LoadTopicOut(TypedDict):
    topic: TopicOut
    entries: list[EntryOut]


@router.get(_BASE + "/topics/{code}")
async def load_topic(grant: ReadGrant, content: ContentDep, code: str) -> LoadTopicOut:
    """一个主题和它的全部有效条目（按编号排）。"""
    topic, entries = await content.load(grant.instance, code)
    return {"topic": topic_view(topic), "entries": [entry_view(e, topic.code) for e in entries]}


class LoadTopicsOut(TypedDict):
    data: list[LoadTopicOut]


@router.post(_BASE + "/topics/batch")
async def load_topics(grant: ReadGrant, content: ContentDep, body: TopicsLoadIn) -> LoadTopicsOut:
    """若干主题和它们的全部有效条目（客户端重建常驻内容时一次取完，不逐个加载）。"""
    loaded = await content.load_many(grant.instance, body.codes)
    return {
        "data": [
            {"topic": topic_view(t), "entries": [entry_view(e, t.code) for e in entries]}
            for t, entries in loaded
        ]
    }


class UpdateTopicOut(TypedDict):
    topic: TopicOut
    changed: list[TopicChangeOut]


@router.patch(_BASE + "/topics/{code}")
async def update_topic(
    grant: WriteGrant, access: AccessDep, content: ContentDep, code: str, body: TopicPatch
) -> UpdateTopicOut:
    inst = await access.lock(grant)
    topic, change = await content.update_topic(
        inst, code, description=body.description, attrs=body.attrs
    )
    return {"topic": topic_view(topic), "changed": [change.as_dict()]}


@router.delete(_BASE + "/topics/{code}", status_code=204)
async def delete_topic(
    grant: WriteGrant, access: AccessDep, content: ContentDep, code: str
) -> Response:
    inst = await access.lock(grant)
    await content.delete_topic(inst, code)
    return Response(status_code=204)


class SplitTopicOut(TypedDict):
    topics: list[TopicOut]
    changed: list[TopicChangeOut]


@router.post(_BASE + "/topics/{code}/split")
async def split_topic(
    grant: WriteGrant, access: AccessDep, content: ContentDep, code: str, body: SplitIn
) -> SplitTopicOut:
    inst = await access.lock(grant)
    created, changes = await content.split(
        inst,
        code,
        SplitPlan(
            body.expected_version,
            [SplitGroup(g.code, g.description, g.entries, g.attrs) for g in body.groups],
        ),
    )
    return {"topics": [topic_view(t) for t in created], "changed": [c.as_dict() for c in changes]}


@router.post(_BASE + "/writes")
async def write(
    grant: WriteGrant, access: AccessDep, content: ContentDep, body: WriteIn
) -> WriteResult:
    inst = await access.lock(grant)
    return await content.write(
        inst,
        WriteRequest(
            topic=body.topic,
            content=body.content,
            remove=list(body.remove),
            occurred_at=body.occurred_at,
            source=body.source,
            origin=body.origin,
            idempotency_key=body.idempotency_key,
        ),
    )


class MoveOut(TypedDict):
    changed: list[TopicChangeOut]


@router.post(_BASE + "/moves")
async def move(grant: WriteGrant, access: AccessDep, content: ContentDep, body: MoveIn) -> MoveOut:
    inst = await access.lock(grant)
    changes = await content.move(inst, list(body.entries), body.to_topic)
    return {"changed": [c.as_dict() for c in changes]}


_ORIGIN_QUERY = Query(None, description='出处过滤：JSON 对象，按包含关系匹配，如 {"thread": "…"}')


class EntriesOut(TypedDict):
    data: list[EntryOut]
    total: int


@router.get(_BASE + "/entries")
async def list_entries(
    grant: ReadGrant,
    content: ContentDep,
    status: str = Query("active", pattern="^(active|deleted|all)$"),
    topic: str | None = None,
    source: str | None = None,
    origin: str | None = _ORIGIN_QUERY,
    q: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> EntriesOut:
    rows, total = await content.browse(
        grant.instance,
        EntryFilter(
            status=status,
            topic=topic,
            source=source,
            origin=_origin_filter(origin),
            q=q,
            limit=limit,
            offset=offset,
        ),
    )
    return {"data": [entry_view(e, c) for e, c in rows], "total": total}


@router.get(_BASE + "/entries/{number}")
async def entry_detail(grant: ReadGrant, content: ContentDep, number: int) -> EntryChainOut:
    return await content.detail(grant.instance, number)


class RestoreEntryOut(TypedDict):
    entry: EntryOut
    changed: list[TopicChangeOut]


@router.post(_BASE + "/entries/{number}/restore")
async def restore_entry(
    grant: WriteGrant,
    access: AccessDep,
    revisions: RevisionDep,
    number: int,
    body: RestoreIn | None = None,
) -> RestoreEntryOut:
    body = body or RestoreIn()
    inst = await access.lock(grant)
    entry, home, changes = await revisions.restore(
        inst, number, topic=body.topic, source=body.source, origin=body.origin
    )
    return {"entry": entry_view(entry, home.code), "changed": [c.as_dict() for c in changes]}


class PurgeEntryOut(TypedDict):
    purged: list[int]
    changed: list[TopicChangeOut]


@router.delete(_BASE + "/entries/{number}")
async def purge_entry(
    grant: OwnerGrant, access: AccessDep, revisions: RevisionDep, number: int
) -> PurgeEntryOut:
    inst = await access.lock(grant)
    gone, changes = await revisions.purge_entry(inst, number)
    return {"purged": gone, "changed": [c.as_dict() for c in changes]}


class RevisionsOut(TypedDict):
    data: list[RevisionOut]
    total: int


@router.get(_BASE + "/revisions")
async def list_revisions(
    grant: ReadGrant,
    revisions: RevisionDep,
    kind: str | None = None,
    source: str | None = None,
    origin: str | None = _ORIGIN_QUERY,
    since: datetime | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> RevisionsOut:
    rows, total = await revisions.history(
        grant.instance,
        RevisionFilter(
            kind=kind,
            source=source,
            origin=_origin_filter(origin),
            since=since,
            limit=limit,
            offset=offset,
        ),
    )
    return {"data": [revision_view(r) for r in rows], "total": total}


class UndoOut(TypedDict):
    revision: RevisionOut
    changed: list[TopicChangeOut]


@router.post(_BASE + "/revisions/{revision_id}/undo")
async def undo(
    grant: WriteGrant,
    access: AccessDep,
    revisions: RevisionDep,
    revision_id: UUID,
    body: UndoIn | None = None,
) -> UndoOut:
    body = body or UndoIn()
    inst = await access.lock(grant)
    rev, changes = await revisions.undo(inst, revision_id, source=body.source, origin=body.origin)
    return {"revision": revision_view(rev), "changed": [c.as_dict() for c in changes]}


def _origin_filter(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise Invalid(t("origin.notObject")) from exc
    if not isinstance(value, dict):
        raise Invalid(t("origin.notObject"))
    return value or None
