from __future__ import annotations

from typing import Annotated, Any, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, SecretStr

from ..notify import BotFormat, Channel, ChannelIn, ChannelKind, MessengerView
from ..wiring import Monitoring
from .deps import PREFIX, Operator, verified

__all__ = ["ChannelRoutes"]


class ChannelBody(BaseModel):
    name: Annotated[str, Field(max_length=60)]
    kind: ChannelKind
    url: SecretStr | None = None
    addresses: Annotated[list[str], Field(max_length=100)] = []
    platform: Annotated[str | None, Field(max_length=32)] = None
    people: Annotated[list[UUID], Field(max_length=200)] = []

    def read(self) -> ChannelIn:
        url = self.url.get_secret_value() if self.url else None
        return ChannelIn(
            self.name,
            self.kind,
            url,
            self.addresses,
            self.platform,
            [str(uid) for uid in self.people],
        )


class PersonOut(TypedDict):
    uid: str
    name: str


class FoundPersonOut(PersonOut):
    account: str


class PeopleOut(TypedDict):
    data: list[FoundPersonOut]


class ChannelOut(TypedDict):
    channel_uuid: UUID
    name: str
    kind: ChannelKind
    bot_format: BotFormat | None
    url_hint: str
    addresses: list[str]
    platform: str | None
    people: list[PersonOut]
    fixed: bool
    last_sent_at: str | None
    failures: int
    last_error: str | None


class ChannelsOut(TypedDict):
    data: list[ChannelOut]
    total: int


class ChannelTestOut(TypedDict):
    error: str | None


class MessengerField(TypedDict):
    code: str
    label: str
    secret: bool


class MessengerOut(TypedDict):
    channel: str
    channel_name: str
    fields: list[MessengerField]
    steps: list[str]
    added: bool
    status: str | None
    reason: str | None


class MessengersOut(TypedDict):
    open: bool
    data: list[MessengerOut]


class MessengerBody(BaseModel):
    credential: Annotated[dict[str, SecretStr], Field(max_length=20)]


class ChannelRoutes:
    def __init__(self, monitoring: Monitoring) -> None:
        self._channels = monitoring.channels
        self._messengers = monitoring.messengers
        self.router = APIRouter(prefix=PREFIX, dependencies=[verified])
        add = self.router.add_api_route
        add("/channels", self.list, methods=["GET"])
        add("/channels", self.create, methods=["POST"])
        add("/channels/{channel_uuid}", self.update, methods=["PUT"])
        add("/channels/{channel_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/channels/{channel_uuid}/test", self.test, methods=["POST"])
        add("/messengers", self.messengers, methods=["GET"])
        add("/messengers/{channel}", self.put_messenger, methods=["PUT"], status_code=204)
        add("/messengers/{channel}", self.delete_messenger, methods=["DELETE"], status_code=204)
        add("/people", self.people, methods=["GET"])

    async def list(self) -> ChannelsOut:
        rows = await self._channels.all()
        return {"data": [_channel(c) for c in rows], "total": len(rows)}

    async def create(self, body: ChannelBody) -> ChannelOut:
        return _channel(await self._channels.create(body.read()))

    async def update(self, channel_uuid: UUID, body: ChannelBody) -> ChannelOut:
        return _channel(await self._channels.update(channel_uuid, body.read()))

    async def delete(self, channel_uuid: UUID) -> None:
        await self._channels.delete(channel_uuid)

    async def test(self, channel_uuid: UUID, who: Operator) -> ChannelTestOut:
        return {"error": await self._channels.test(channel_uuid, who)}

    async def messengers(self) -> MessengersOut:
        """各个渠道里用来给个人发通知的机器人；open=false 是没有接入消息服务。"""
        views = await self._messengers.views()
        return {"open": self._messengers.open, "data": [_messenger(v) for v in views]}

    async def put_messenger(self, channel: str, body: MessengerBody) -> None:
        """添加这个渠道的机器人，已经有的更换凭据。凭据只交给消息服务，本服务不存。"""
        fields = {k: v.get_secret_value() for k, v in body.credential.items()}
        await self._messengers.put(channel, fields)

    async def delete_messenger(self, channel: str) -> None:
        await self._messengers.delete(channel)

    async def people(self, q: Annotated[str, Query(max_length=60)] = "") -> PeopleOut:
        """按姓名、账号找平台自己企业里的员工，最多 20 个。"""
        found = await self._messengers.search(q)
        return {"data": [{"uid": p.uid, "name": p.name, "account": p.account} for p in found]}


def _messenger(view: MessengerView) -> MessengerOut:
    channel, bot = view.channel, view.bot
    known: dict[str, Any] = bot or {}
    return {
        "channel": channel["code"],
        "channel_name": channel["name"],
        "fields": channel["fields"],
        "steps": channel["steps"],
        "added": bot is not None,
        "status": known.get("status"),
        "reason": known.get("reason"),
    }


def _channel(row: Channel) -> ChannelOut:
    return {
        "channel_uuid": row.channel_uuid,
        "name": row.name,
        "kind": ChannelKind(row.kind),
        "bot_format": BotFormat(row.bot_format) if row.bot_format else None,
        "url_hint": row.url_hint,
        "addresses": row.addresses,
        "platform": row.platform,
        "people": [{"uid": p["uid"], "name": p["name"]} for p in row.people],
        "fixed": row.fixed,
        "last_sent_at": iso(row.last_sent_at) if row.last_sent_at else None,
        "failures": row.failures,
        "last_error": row.last_error,
    }
