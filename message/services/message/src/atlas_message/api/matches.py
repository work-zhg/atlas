from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..console import MatchFilter, MatchRow, MatchState
from .deps import ManagerDep, MessageDep, SessionDep

router = APIRouter(prefix="/v1/bots/{bot_uuid}/matches", tags=["账号匹配"])


class MatchOut(TypedDict):
    uid: str
    name: str
    dept: str | None
    phone: str | None
    state: MatchState
    reason: str | None
    advice: str | None
    checked_at: str | None


class MatchPageOut(TypedDict):
    items: list[MatchOut]
    total: int


class PeopleIn(BaseModel):
    uids: list[UUID] = Field(min_length=1, max_length=20)


def _view(r: MatchRow) -> MatchOut:
    return {
        "uid": r.uid,
        "name": r.name,
        "dept": r.dept,
        "phone": r.phone,
        "state": r.state,
        "reason": r.reason,
        "advice": r.advice,
        "checked_at": iso(r.checked_at) if r.checked_at else None,
    }


@router.get("")
async def matches(
    bot_uuid: UUID,
    _: ManagerDep,
    ms: MessageDep,
    session: SessionDep,
    show: MatchFilter = MatchFilter.ALL,
    q: Annotated[str, Query(max_length=50)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MatchPageOut:
    bot = await ms.bots(session).get(bot_uuid)
    found = await ms.matches(session).page(bot, show=show, q=q, page=page, size=size)
    return {"items": [_view(r) for r in found.items], "total": found.total}


@router.post("")
async def match_again(
    bot_uuid: UUID, body: PeopleIn, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> list[MatchOut]:
    """现在就按手机号重新找这几个人，不等发通知时再找。"""
    bot = await ms.bots(session).get(bot_uuid)
    rows = await ms.matches(session).refresh(bot, [str(u) for u in body.uids])
    return [_view(r) for r in rows]
