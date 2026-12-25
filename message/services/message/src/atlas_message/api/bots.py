from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, SecretStr

from ..bots import Bot, BotStatus
from ..wiring import Message
from .deps import ManagerDep, MessageDep, SessionDep, SystemDep

router = APIRouter(prefix="/v1", tags=["机器人"])


class FieldOut(TypedDict):
    code: str
    label: str
    secret: bool


class ChannelOut(TypedDict):
    code: str
    name: str
    fields: list[FieldOut]
    steps: list[str]


class BotOut(TypedDict):
    id: str
    channel: str
    channel_name: str
    name: str
    system: str
    system_name: str
    status: BotStatus
    reason: str | None
    connected: bool
    last_in_at: str | None
    created_at: str


class BotPageOut(TypedDict):
    items: list[BotOut]
    total: int


class CredentialIn(BaseModel):
    credential: dict[str, SecretStr] = Field(max_length=20)

    def fields(self) -> dict[str, str]:
        return {k: v.get_secret_value() for k, v in self.credential.items()}


class BotIn(CredentialIn):
    id: UUID | None = None
    channel: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=50)


class BotIdsIn(BaseModel):
    ids: list[UUID] = Field(max_length=200)


async def _views(ms: Message, bots: list[Bot]) -> list[BotOut]:
    connected = await ms.presence.connected([b.bot_uuid for b in bots])
    return [
        {
            "id": str(b.bot_uuid),
            "channel": b.channel,
            "channel_name": ms.channels.get(b.channel).spec.name,
            "name": b.name,
            "system": b.owner_system,
            "system_name": ms.systems.name(b.owner_system),
            "status": BotStatus(b.status),
            "reason": b.reason,
            "connected": b.usable and b.bot_uuid in connected,
            "last_in_at": iso(b.last_in_at) if b.last_in_at else None,
            "created_at": iso(b.created_at),
        }
        for b in bots
    ]


@router.get("/channels")
async def channels(_: SystemDep, ms: MessageDep) -> list[ChannelOut]:
    return [
        {
            "code": s.code,
            "name": s.name,
            "fields": [{"code": f.code, "label": f.label, "secret": f.secret} for f in s.fields],
            "steps": list(s.steps),
        }
        for s in ms.channels.specs()
    ]


@router.post("/bots", status_code=201)
async def create_bot(body: BotIn, c: SystemDep, ms: MessageDep, session: SessionDep) -> BotOut:
    bot = await ms.bots(session).create(
        c.code,
        bot_uuid=body.id,
        channel=body.channel,
        name=body.name,
        fields=body.fields(),
        by=c.uid,
    )
    return (await _views(ms, [bot]))[0]


@router.post("/bots/batch")
async def bots_by_id(
    body: BotIdsIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> list[BotOut]:
    return await _views(ms, await ms.bots(session).many(c.code, body.ids))


@router.put("/bots/{bot_uuid}/credential")
async def replace_credential(
    bot_uuid: UUID, body: CredentialIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> BotOut:
    bot = await ms.bots(session).replace_credential(bot_uuid, body.fields(), system=c.code)
    return (await _views(ms, [bot]))[0]


@router.delete("/bots/{bot_uuid}", status_code=204)
async def delete_bot(bot_uuid: UUID, c: SystemDep, ms: MessageDep, session: SessionDep) -> Response:
    await ms.bots(session).delete(bot_uuid, system=c.code)
    return Response(status_code=204)


@router.get("/bots")
async def list_bots(
    _: ManagerDep,
    ms: MessageDep,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> BotPageOut:
    rows, total = await ms.bots(session).page(page=page, size=size)
    return {"items": await _views(ms, rows), "total": total}


@router.post("/bots/{bot_uuid}/disable")
async def disable_bot(bot_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep) -> BotOut:
    bots = ms.bots(session)
    bot = await bots.get(bot_uuid, lock=True)
    await bots.disable(bot, "管理员停用了这个机器人")
    return (await _views(ms, [bot]))[0]


@router.post("/bots/{bot_uuid}/enable")
async def enable_bot(bot_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep) -> BotOut:
    bots = ms.bots(session)
    bot = await bots.get(bot_uuid, lock=True)
    await bots.enable(bot)
    return (await _views(ms, [bot]))[0]
