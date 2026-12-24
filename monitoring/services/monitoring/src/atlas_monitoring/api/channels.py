"""/ops/v1/monitoring/channels：通知渠道。群机器人的地址只进不出。"""

from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter
from pydantic import BaseModel, Field, SecretStr

from ..notify import BotFormat, Channel, ChannelIn, ChannelKind
from ..wiring import Monitoring
from .deps import PREFIX, Operator, verified

__all__ = ["ChannelRoutes"]


class ChannelBody(BaseModel):
    name: Annotated[str, Field(max_length=60)]
    kind: ChannelKind
    #: 群机器人的地址。改的时候不填 = 不换
    url: SecretStr | None = None
    addresses: Annotated[list[str], Field(max_length=100)] = []

    def read(self) -> ChannelIn:
        url = self.url.get_secret_value() if self.url else None
        return ChannelIn(self.name, self.kind, url, self.addresses)


class ChannelOut(TypedDict):
    channel_uuid: UUID
    name: str
    kind: ChannelKind
    bot_format: BotFormat | None
    #: 群机器人地址的最后几位，看得出是哪一个
    url_hint: str
    addresses: list[str]
    fixed: bool
    last_sent_at: str | None
    failures: int
    last_error: str | None


class ChannelsOut(TypedDict):
    data: list[ChannelOut]
    total: int


class ChannelTestOut(TypedDict):
    #: 没发出去的原因；空 = 发出去了
    error: str | None


class ChannelRoutes:
    def __init__(self, monitoring: Monitoring) -> None:
        self._channels = monitoring.channels
        self.router = APIRouter(prefix=PREFIX, dependencies=[verified])
        add = self.router.add_api_route
        add("/channels", self.list, methods=["GET"])
        add("/channels", self.create, methods=["POST"])
        add("/channels/{channel_uuid}", self.update, methods=["PUT"])
        add("/channels/{channel_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/channels/{channel_uuid}/test", self.test, methods=["POST"])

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


def _channel(row: Channel) -> ChannelOut:
    return {
        "channel_uuid": row.channel_uuid,
        "name": row.name,
        "kind": ChannelKind(row.kind),
        "bot_format": BotFormat(row.bot_format) if row.bot_format else None,
        "url_hint": row.url_hint,
        "addresses": row.addresses,
        "fixed": row.fixed,
        "last_sent_at": iso(row.last_sent_at) if row.last_sent_at else None,
        "failures": row.failures,
        "last_error": row.last_error,
    }
