from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from .deps import PushedDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/internal/v1", tags=["internal"])


class PushIn(BaseModel):
    key: UUID
    commit: str = Field(pattern=r"^[0-9a-f]{40,64}$")


@router.post("/pushes", status_code=204)
async def pushed(body: PushIn, tenant: PushedDep, wiki: WikiDep, session: SessionDep) -> Response:
    """代码仓库服务核对过推送通知的来源再转来。只记下要更新到哪次提交，后台去做；重复、乱序都没关系。"""
    project = await wiki.projects(session).repo.get(body.key)
    if project is not None and project.archived_at is None:
        search = wiki.search(session)
        await search.want(body.key, body.commit)
        await session.commit()
        search.update_soon(body.key)
    return Response(status_code=204)
