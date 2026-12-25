from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ..outbound import Notice, Outgoing, SendStatus
from .deps import MessageDep, SessionDep, SystemDep

router = APIRouter(prefix="/v1", tags=["消息"])

type ClientId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class MessageIn(BaseModel):
    id: ClientId
    chat_id: UUID
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=100_000)


class MessagesIn(BaseModel):
    messages: list[MessageIn] = Field(min_length=1, max_length=100)


class AcceptedOut(TypedDict):
    accepted: int


class MessageIdsIn(BaseModel):
    ids: list[ClientId] = Field(max_length=200)


class MessageStatusOut(TypedDict):
    id: str
    status: SendStatus
    reason: str | None


@router.post("/messages", status_code=202)
async def send(body: MessagesIn, c: SystemDep, ms: MessageDep, session: SessionDep) -> AcceptedOut:
    await ms.outbound(session).submit(
        c.code, [Outgoing(m.id, m.chat_id, m.title, m.text) for m in body.messages]
    )
    return {"accepted": len(body.messages)}


@router.post("/messages/batch")
async def statuses(
    body: MessageIdsIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> list[MessageStatusOut]:
    return [
        {"id": r.client_id, "status": r.status, "reason": r.reason}
        for r in await ms.outbound(session).results(c.code, body.ids)
    ]


class NoticeIn(BaseModel):
    id: ClientId
    bot_id: UUID
    to: list[UUID] = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=20_000)


class NoticesIn(BaseModel):
    notices: list[NoticeIn] = Field(min_length=1, max_length=20)


class NoticeIdsIn(BaseModel):
    ids: list[ClientId] = Field(max_length=20)


class PersonStatusOut(TypedDict):
    uid: str
    status: SendStatus
    reason: str | None


class NoticeStatusOut(TypedDict):
    id: str
    people: list[PersonStatusOut]


@router.post("/notices", status_code=202)
async def notify(body: NoticesIn, c: SystemDep, ms: MessageDep, session: SessionDep) -> AcceptedOut:
    """按人发通知：to 是用户中心的员工编号，不用先有会话，也不用对方验证过。

    同一个 id 只发一次；发没发到用 /v1/notices/batch 逐人看。
    """
    await ms.outbound(session).submit_notices(
        c.code,
        [Notice(n.id, n.bot_id, [str(u) for u in n.to], n.title, n.text) for n in body.notices],
    )
    return {"accepted": len(body.notices)}


@router.post("/notices/batch")
async def notice_statuses(
    body: NoticeIdsIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> list[NoticeStatusOut]:
    return [
        {
            "id": r.client_id,
            "people": [{"uid": p.uid, "status": p.status, "reason": p.reason} for p in r.people],
        }
        for r in await ms.outbound(session).notice_results(c.code, body.ids)
    ]
