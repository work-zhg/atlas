from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import current_locale, iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..notify import (
    BotFormat,
    BotView,
    Channel,
    ChannelIn,
    ChannelKind,
    SystemAlerts,
    channel_title,
)
from ..wiring import Monitoring
from .deps import PREFIX, Operator, verified

__all__ = ["ChannelRoutes"]


class ChannelBody(BaseModel):
    name: Annotated[str, Field(max_length=60)]
    kind: ChannelKind
    addresses: Annotated[list[str], Field(max_length=100)] = []
    bot_uuid: UUID | None = None
    people: Annotated[list[UUID], Field(max_length=200)] = []
    system_alerts: SystemAlerts = SystemAlerts.NONE
    locale: Annotated[str, Field(max_length=20)] | None = None

    def read(self) -> ChannelIn:
        return ChannelIn(
            self.name,
            self.kind,
            self.addresses,
            self.bot_uuid,
            [str(uid) for uid in self.people],
            self.system_alerts,
            self.locale or current_locale(),
        )


class PersonOut(TypedDict):
    uid: str
    name: str


class FoundPersonOut(PersonOut):
    account: str


class PeopleOut(TypedDict):
    data: list[FoundPersonOut]


class BotOut(TypedDict):
    uuid: UUID
    name: str
    channel_name: str


class BotsOut(TypedDict):
    open: bool
    data: list[BotOut]
    total: int


class ChannelBotOut(TypedDict):
    uuid: UUID
    status: str
    name: str | None
    channel_name: str | None
    reason: str | None


class ChannelOut(TypedDict):
    channel_uuid: UUID
    name: str
    kind: ChannelKind
    bot_format: BotFormat | None
    url_hint: str
    addresses: list[str]
    bot: ChannelBotOut | None
    people: list[PersonOut]
    system_alerts: SystemAlerts
    locale: str
    fixed: bool
    last_sent_at: str | None
    failures: int
    last_error: str | None


type Channels = list[ChannelOut]


class ChannelsOut(TypedDict):
    data: Channels
    total: int


class ChannelTestOut(TypedDict):
    error: str | None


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
        add("/channels/bots", self.bots, methods=["GET"])
        add("/people", self.people, methods=["GET"])

    async def list(self) -> ChannelsOut:
        rows = await self._channels.all()
        return {"data": await self._views(rows), "total": len(rows)}

    async def _views(self, rows: Sequence[Channel]) -> Channels:
        bots = await self._messengers.views({c.bot_uuid for c in rows if c.bot_uuid})
        return [_channel(c, bots) for c in rows]

    async def create(self, body: ChannelBody) -> ChannelOut:
        return (await self._views([await self._channels.create(body.read())]))[0]

    async def update(self, channel_uuid: UUID, body: ChannelBody) -> ChannelOut:
        return (await self._views([await self._channels.update(channel_uuid, body.read())]))[0]

    async def delete(self, channel_uuid: UUID) -> None:
        await self._channels.delete(channel_uuid)

    async def test(self, channel_uuid: UUID, who: Operator) -> ChannelTestOut:
        return {"error": await self._channels.test(channel_uuid, who)}

    async def bots(
        self, kind: ChannelKind, q: Annotated[str, Query(max_length=50)] = ""
    ) -> BotsOut:
        """消息服务里分给监控告警的机器人，最多 20 个，其余的按名称搜索。

        kind=bot 是群机器人，person 是能按人发的机器人；open=false 是没有接入消息服务。
        """
        if not self._messengers.open or kind is ChannelKind.MAIL:
            return {"open": self._messengers.open, "data": [], "total": 0}
        found, total = await self._messengers.selectable(kind, q)
        return {
            "open": True,
            "data": [
                {"uuid": b.uuid, "name": b.name or "", "channel_name": b.channel_name or ""}
                for b in found
            ],
            "total": total,
        }

    async def people(self, q: Annotated[str, Query(max_length=60)] = "") -> PeopleOut:
        """按姓名、账号找平台自己企业里的员工，最多 20 个。"""
        found = await self._messengers.search(q)
        return {"data": [{"uid": p.uid, "name": p.name, "account": p.account} for p in found]}


def _bot(uuid: UUID, bots: dict[UUID, BotView]) -> ChannelBotOut:
    b = bots.get(uuid) or BotView(uuid, "unknown")
    return {
        "uuid": uuid,
        "status": b.status,
        "name": b.name,
        "channel_name": b.channel_name,
        "reason": b.reason,
    }


def _channel(row: Channel, bots: dict[UUID, BotView]) -> ChannelOut:
    return {
        "channel_uuid": row.channel_uuid,
        "name": channel_title(row.name),
        "kind": ChannelKind(row.kind),
        "bot_format": BotFormat(row.bot_format) if row.bot_format else None,
        "url_hint": row.url_hint,
        "addresses": row.addresses,
        "bot": _bot(row.bot_uuid, bots) if row.bot_uuid else None,
        "people": [{"uid": p["uid"], "name": p["name"]} for p in row.people],
        "system_alerts": SystemAlerts(row.system_alerts),
        "locale": row.locale,
        "fixed": row.fixed,
        "last_sent_at": iso(row.last_sent_at) if row.last_sent_at else None,
        "failures": row.failures,
        "last_error": row.problem,
    }
