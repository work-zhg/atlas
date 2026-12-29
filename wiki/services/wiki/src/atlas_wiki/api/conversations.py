from __future__ import annotations

from datetime import datetime
from typing import TypedDict
from uuid import UUID

from fastapi import APIRouter

from ..access import decide
from ..conversations import ChangedFile, ConversationChange
from .deps import CallerDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["对话的改动"])


class TouchedProjectOut(TypedDict):
    id: UUID
    name: str
    editable: bool


class ConversationChangeOut(TypedDict):
    project_id: UUID
    commit: str
    at: datetime
    title: str
    author: str
    edited_by: str | None
    source: str | None
    reverts: str | None
    undone_by: str | None
    files: list[ChangedFile]
    total: int


class ConversationChangesOut(TypedDict):
    projects: list[TouchedProjectOut]
    changes: list[ConversationChangeOut]
    hidden: list[datetime]


def _change(c: ConversationChange) -> ConversationChangeOut:
    return {
        "project_id": c.project_uuid,
        "commit": c.commit_id,
        "at": c.at,
        "title": c.title,
        "author": c.author,
        "edited_by": c.edited_by,
        "source": c.source,
        "reverts": c.reverts,
        "undone_by": c.undone_by,
        "files": c.files,
        "total": c.total,
    }


@router.get("/conversations/{thread_id}/changes")
async def conversation_changes(
    thread_id: UUID, c: CallerDep, wiki: WikiDep, session: SessionDep
) -> ConversationChangesOut:
    """一段对话改了哪些文件，旧的在前，最多最近 200 次修改。

    projects 是它准备修改过的项目，最近的在前。改动来自仓库的提交记录，不经过智能体。
    本人看不到的项目不给名称和内容，只在 hidden 里给改动的时间。
    """
    found = await wiki.conversations(session).changes(c, thread_id)
    return {
        "projects": [
            {
                "id": p.project_uuid,
                "name": p.name,
                "editable": decide(p, found.visible.level(p.project_uuid)).allowed,
            }
            for p in found.projects
        ],
        "changes": [_change(x) for x in found.changes],
        "hidden": list(found.hidden),
    }
