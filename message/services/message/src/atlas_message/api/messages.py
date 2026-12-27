from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ..channels import Button
from ..outbound import Notice, Outgoing, SendStatus
from .deps import MessageDep, SessionDep, SystemDep

router = APIRouter(prefix="/v1", tags=["消息"])

type ClientId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ButtonIn(BaseModel):
    text: str = Field(min_length=1, max_length=20)
    url: str = Field(max_length=2000, pattern=r"^https?://")

    def button(self) -> Button:
        return Button(self.text, self.url)


class LiveIn(BaseModel):
    id: ClientId
    chat_id: UUID
    text: str = Field(default="", max_length=100_000)


class LiveOut(TypedDict):
    live: bool
    wait_s: float


class MessageIn(BaseModel):
    id: ClientId
    chat_id: UUID
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=100_000)
    button: ButtonIn | None = None
    live: ClientId | None = None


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
    """发到会话里。button 是消息底部的链接按钮；live 是要收尾的那条「正在写」的编号。"""
    await ms.outbound(session).submit(
        c.code,
        [
            Outgoing(
                m.id, m.chat_id, m.title, m.text, m.button.button() if m.button else None, m.live
            )
            for m in body.messages
        ],
    )
    return {"accepted": len(body.messages)}


@router.put("/messages/live")
async def write_live(body: LiveIn, c: SystemDep, ms: MessageDep, session: SessionDep) -> LiveOut:
    """边写边更新：每次交到目前为止的全文，同一个 id 更新同一条；text 为空只显示「处理中」。

    live 为 false：这个机器人不支持或没开启，不用再交，写完用 /v1/messages 发一条就行。
    wait_s：过多久再交下一次。写完了用 /v1/messages 发全文，live 填这里的 id。
    """
    state = await ms.live(session).write(c.code, body.id, body.chat_id, body.text)
    return {"live": state.live, "wait_s": state.wait_s}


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
    to: list[UUID] = Field(default_factory=list, max_length=200)
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=20_000)
    button: ButtonIn | None = None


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
    status: SendStatus
    reason: str | None
    people: list[PersonStatusOut]


@router.post("/notices", status_code=202)
async def notify(body: NoticesIn, c: SystemDep, ms: MessageDep, session: SessionDep) -> AcceptedOut:
    """按人发通知：to 是用户中心的员工编号，不用先有会话，也不用对方验证过。

    群机器人发到它所在的群，to 留空。

    标题会显示在正文上面，正文里不用再写；button 是底部的链接按钮。

    同一个 id 只发一次；发没发到用 /v1/notices/batch 逐人看。
    """
    await ms.outbound(session).submit_notices(
        c.code,
        [
            Notice(
                n.id,
                n.bot_id,
                [str(u) for u in n.to],
                n.title,
                n.text,
                n.button.button() if n.button else None,
            )
            for n in body.notices
        ],
    )
    return {"accepted": len(body.notices)}


@router.post("/notices/batch")
async def notice_statuses(
    body: NoticeIdsIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> list[NoticeStatusOut]:
    return [
        {
            "id": r.client_id,
            "status": r.status,
            "reason": r.reason,
            "people": [{"uid": p.uid, "status": p.status, "reason": p.reason} for p in r.people],
        }
        for r in await ms.outbound(session).notice_results(c.code, body.ids)
    ]
