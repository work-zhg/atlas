from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, SecretStr

from ..bots import Bot, BotStatus
from ..outbound import SendStatus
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


class BotRowOut(BotOut):
    created_by: str


class BotPageOut(TypedDict):
    items: list[BotRowOut]
    total: int


class LastSendOut(TypedDict):
    at: str
    status: SendStatus
    reason: str | None


class BotDetailOut(BotRowOut):
    fields: list[FieldOut]
    last_send: LastSendOut | None


class NamedOut(TypedDict):
    code: str
    name: str


class OptionsOut(TypedDict):
    systems: list[NamedOut]
    channels: list[NamedOut]


class TestOut(TypedDict):
    record_id: str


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


def _fields(ms: Message, channel: str) -> list[FieldOut]:
    spec = ms.channels.get(channel).spec
    return [{"code": f.code, "label": f.label, "secret": f.secret} for f in spec.fields]


async def _rows(ms: Message, bots: list[Bot]) -> list[BotRowOut]:
    names = await ms.access.names({b.created_by for b in bots})
    return [
        {**view, "created_by": names.get(b.created_by) or view["system_name"]}
        for b, view in zip(bots, await _views(ms, bots), strict=True)
    ]


@router.get("/options")
async def options(_: ManagerDep, ms: MessageDep) -> OptionsOut:
    return {
        "systems": [{"code": s.code, "name": s.name} for s in ms.systems.entries()],
        "channels": [{"code": s.code, "name": s.name} for s in ms.channels.specs()],
    }


@router.get("/channels")
async def channels(_: SystemDep, ms: MessageDep) -> list[ChannelOut]:
    return [
        {
            "code": s.code,
            "name": s.name,
            "fields": _fields(ms, s.code),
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
    q: Annotated[str, Query(max_length=50)] = "",
    system: str | None = None,
    channel: str | None = None,
) -> BotPageOut:
    rows, total = await ms.bots(session).page(
        page=page, size=size, q=q, system=system, channel=channel
    )
    return {"items": await _rows(ms, rows), "total": total}


@router.get("/bots/{bot_uuid}")
async def bot_detail(
    bot_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> BotDetailOut:
    bot = await ms.bots(session).get(bot_uuid)
    last = await ms.outbound(session).last_of(bot_uuid)
    return {
        **(await _rows(ms, [bot]))[0],
        "fields": _fields(ms, bot.channel),
        "last_send": {
            "at": iso(last.updated_at),
            "status": SendStatus(last.status),
            "reason": last.error,
        }
        if last is not None
        else None,
    }


@router.post("/bots/{bot_uuid}/credential", status_code=204)
async def manager_replaces_credential(
    bot_uuid: UUID, body: CredentialIn, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> Response:
    """管理员更换凭据；所属系统自己换用 PUT。"""
    await ms.bots(session).replace_credential(bot_uuid, body.fields(), system=None)
    return Response(status_code=204)


@router.post("/bots/{bot_uuid}/test", status_code=202)
async def test_bot(bot_uuid: UUID, p: ManagerDep, ms: MessageDep, session: SessionDep) -> TestOut:
    """发一条测试消息给自己；结果看返回的那条消息记录。"""
    bot = await ms.bots(session).get(bot_uuid)
    return {"record_id": str(await ms.outbound(session).test(bot, p.uid))}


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
