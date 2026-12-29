from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from fastapi import APIRouter, Query

from ..access import EditRefusal, decide
from ..content import FileKind
from .deps import CallerDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["搜索"])

Words = Annotated[str, Query(max_length=200)]


class HitOut(TypedDict):
    project_id: UUID
    project_name: str
    path: str
    kind: FileKind
    snippet: str
    in_name: bool
    editable: bool


class ProjectHitOut(TypedDict):
    id: UUID
    name: str
    description: str
    editable: bool


class SearchOut(TypedDict):
    projects: list[ProjectHitOut]
    items: list[HitOut]
    total: int
    indexing: bool


@router.get("/search")
async def search(
    c: CallerDep,
    wiki: WikiDep,
    session: SessionDep,
    q: Words = "",
    project_id: UUID | None = None,
    agent_uid: Annotated[str | None, Query(max_length=64)] = None,
    offset: Annotated[int, Query(ge=0, le=1000)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchOut:
    """搜项目名、文件名和文件里的文字，只搜看得到的项目。

    页面、输入框的「引用 Wiki」、智能体的「查找」用同一个接口。agent_uid 是数字员工时，
    只给本人和它都看得到的。editable 按 30 秒内的权限判断，真正修改之前再用 checkout 确认。
    q 为空时只列项目。写了 project_id 时，indexing 为真表示这个项目的搜索还没建好，结果不全；
    已归档的项目只有写了 project_id 才搜得到。
    """
    service = wiki.search(session)
    projects, visible = await service.projects(c, q, agent_uid=agent_uid, limit=limit)
    if project_id is not None or offset:
        projects = []
    hits, total = await service.search(
        c, q, project=project_id, agent_uid=agent_uid, offset=offset, limit=limit
    )
    known = await wiki.projects(session).repo.many(
        {*(p.project_uuid for p in projects), *(h.project_uuid for h in hits)}
    )
    editable = {
        i: decide(p, visible.level(i)).reason in (None, EditRefusal.GIT_DOWN)
        for i, p in known.items()
    }
    return {
        "projects": [
            {
                "id": p.project_uuid,
                "name": p.name,
                "description": p.description,
                "editable": editable.get(p.project_uuid, False),
            }
            for p in projects
        ],
        "items": [
            {
                "project_id": h.project_uuid,
                "project_name": h.project_name,
                "path": h.path,
                "kind": h.kind,
                "snippet": h.snippet,
                "in_name": h.in_name,
                "editable": editable.get(h.project_uuid, False),
            }
            for h in hits
        ],
        "total": total,
        "indexing": project_id is not None and await service.indexing(project_id, visible),
    }
