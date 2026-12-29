from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from ..bots import Bot, BotStatus
from ..channels import ChannelKind, ChannelSpec
from ..errors import Invalid
from ..i18n import t
from ..outbound import SendStatus
from ..wiring import Message
from .deps import ManagerDep, MessageDep, SessionDep, SystemDep

router = APIRouter(prefix="/v1", tags=["机器人"])


class FieldOut(TypedDict):
    code: str
    label: str
    secret: bool
    required: bool


class OptionOut(TypedDict):
    code: str
    label: str
    hint: str


class ChannelOut(TypedDict):
    code: str
    name: str
    kind: ChannelKind


class ChannelFormOut(ChannelOut):
    fields: list[FieldOut]
    steps: list[str]
    options: list[OptionOut]


class BotOut(TypedDict):
    id: str
    channel: str
    channel_name: str
    kind: ChannelKind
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


class SelectableOut(TypedDict):
    items: list[BotOut]
    total: int


class LastSendOut(TypedDict):
    at: str
    status: SendStatus
    reason: str | None


class BotDetailOut(BotRowOut):
    channel_form: ChannelFormOut
    options: dict[str, str]
    last_send: LastSendOut | None


class NamedOut(TypedDict):
    code: str
    name: str


class OptionsOut(TypedDict):
    systems: list[NamedOut]
    channels: list[ChannelFormOut]


class TestOut(TypedDict):
    record_id: str


class CredentialIn(BaseModel):
    credential: dict[str, SecretStr] = Field(max_length=20)

    def fields(self) -> dict[str, str]:
        return {k: v.get_secret_value() for k, v in self.credential.items()}


class OptionsIn(BaseModel):
    options: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=dict, max_length=20
    )


class BotEditIn(OptionsIn):
    name: str = Field(min_length=1, max_length=50)


class BotIn(CredentialIn, BotEditIn):
    system: str = Field(min_length=1, max_length=64)
    channel: str = Field(min_length=1, max_length=32)


class BotIdsIn(BaseModel):
    ids: list[UUID] = Field(max_length=200)


async def _views(ms: Message, bots: list[Bot]) -> list[BotOut]:
    connected = await ms.presence.connected([b.bot_uuid for b in bots])
    return [
        {
            "id": str(b.bot_uuid),
            "channel": b.channel,
            "channel_name": spec.name,
            "kind": spec.kind,
            "name": b.name,
            "system": b.owner_system,
            "system_name": ms.systems.name(b.owner_system),
            "status": BotStatus(b.status),
            "reason": b.problem,
            "connected": b.usable and (spec.kind == "group" or b.bot_uuid in connected),
            "last_in_at": iso(b.last_in_at) if b.last_in_at else None,
            "created_at": iso(b.created_at),
        }
        for b in bots
        for spec in (ms.channels.get(b.channel).spec,)
    ]


def _form(spec: ChannelSpec) -> ChannelFormOut:
    return {
        "code": spec.code,
        "name": spec.name,
        "kind": spec.kind,
        "fields": [
            {"code": f.code, "label": f.label, "secret": f.secret, "required": f.required}
            for f in spec.fields
        ],
        "steps": list(spec.steps),
        "options": [{"code": o.code, "label": o.label, "hint": o.hint} for o in spec.options],
    }


async def _rows(ms: Message, bots: list[Bot]) -> list[BotRowOut]:
    names = await ms.access.names({b.created_by for b in bots})
    return [
        {**view, "created_by": names.get(b.created_by) or view["system_name"]}
        for b, view in zip(bots, await _views(ms, bots), strict=True)
    ]


@router.get("/options")
async def options(_: ManagerDep, ms: MessageDep) -> OptionsOut:
    return {
        "systems": [{"code": s.code, "name": s.title} for s in ms.systems.entries()],
        "channels": [_form(s) for s in ms.channels.specs()],
    }


@router.get("/channels")
async def channels(_: SystemDep, ms: MessageDep) -> list[ChannelOut]:
    return [{"code": s.code, "name": s.name, "kind": s.kind} for s in ms.channels.specs()]


@router.get("/bots/selectable")
async def selectable_bots(
    c: SystemDep,
    ms: MessageDep,
    session: SessionDep,
    kind: ChannelKind = "app",
    channel: str | None = None,
    q: Annotated[str, Query(max_length=50)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SelectableOut:
    """调用的系统可以选用的机器人：在消息服务创建、归这个系统、状态正常。

    kind：app 能和人对话、按人发通知；group 是群机器人，只能往所在的群发。
    """
    rows, total = await ms.bots(session).selectable(
        c.code, kind=kind, channel=channel, q=q, page=page, size=size
    )
    return {"items": await _views(ms, rows), "total": total}


@router.post("/bots/batch")
async def bots_by_id(
    body: BotIdsIn, c: SystemDep, ms: MessageDep, session: SessionDep
) -> list[BotOut]:
    return await _views(ms, await ms.bots(session).many(c.code, body.ids))


@router.post("/bots", status_code=201)
async def create_bot(body: BotIn, p: ManagerDep, ms: MessageDep, session: SessionDep) -> BotOut:
    """机器人只在这里创建。system 是收消息、能选用它的系统，创建后不能改。"""
    if ms.systems.find(body.system) is None:
        raise Invalid("SYSTEM_UNKNOWN", t("bot.ownerMissing"))
    bot = await ms.bots(session).create(
        body.system,
        channel=body.channel,
        name=body.name,
        fields=body.fields(),
        options=body.options,
        by=p.uid,
    )
    return (await _views(ms, [bot]))[0]


@router.put("/bots/{bot_uuid}")
async def edit_bot(
    bot_uuid: UUID, body: BotEditIn, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> BotOut:
    """改名称和渠道的可选设置，例如钉钉的 AI 卡片模板；没给的设置清空。"""
    bot = await ms.bots(session).edit(bot_uuid, name=body.name, options=body.options)
    return (await _views(ms, [bot]))[0]


@router.delete("/bots/{bot_uuid}", status_code=204)
async def delete_bot(
    bot_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> Response:
    await ms.bots(session).delete(bot_uuid)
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
    kind: ChannelKind | None = None,
) -> BotPageOut:
    rows, total = await ms.bots(session).page(
        page=page, size=size, q=q, system=system, channel=channel, kind=kind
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
        "channel_form": _form(ms.channels.get(bot.channel).spec),
        "options": bot.options,
        "last_send": {
            "at": iso(last.updated_at),
            "status": SendStatus(last.status),
            "reason": last.problem,
        }
        if last is not None
        else None,
    }


@router.post("/bots/{bot_uuid}/credential", status_code=204)
async def replace_credential(
    bot_uuid: UUID, body: CredentialIn, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> Response:
    await ms.bots(session).replace_credential(bot_uuid, body.fields())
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
    await bots.disable(bot, t("bot.disabledByAdmin"))
    return (await _views(ms, [bot]))[0]


@router.post("/bots/{bot_uuid}/enable")
async def enable_bot(bot_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep) -> BotOut:
    bots = ms.bots(session)
    bot = await bots.get(bot_uuid, lock=True)
    await bots.enable(bot)
    return (await _views(ms, [bot]))[0]
