from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import current_locale, iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..notify import ChannelKind, channel_title
from ..notify.channels import ChannelDraft, ChannelView
from ..wiring import Monitoring
from .deps import PREFIX, MemberDep

__all__ = ["ChannelRoutes"]


class ChannelIn(BaseModel):
    name: Annotated[str, Field(max_length=60)]
    kind: ChannelKind
    bot_uuid: UUID | None = None
    people: Annotated[list[UUID], Field(max_length=200)] = []
    addresses: Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=50)] = []
    locale: Annotated[str, Field(max_length=20)] | None = None

    def read(self) -> ChannelDraft:
        people = [str(uid) for uid in self.people]
        locale = self.locale or current_locale()
        return ChannelDraft(self.name, self.kind, self.bot_uuid, people, self.addresses, locale)


class MemberOut(TypedDict):
    uid: str
    name: str


class FoundMemberOut(MemberOut):
    account: str


class MembersOut(TypedDict):
    data: list[FoundMemberOut]


class GroupBotOut(TypedDict):
    uuid: UUID
    name: str
    channel_name: str


class GroupBotsOut(TypedDict):
    open: bool
    data: list[GroupBotOut]
    total: int


class UsedBotOut(TypedDict):
    uuid: UUID
    status: str
    name: str | None
    channel_name: str | None
    reason: str | None


class ChannelOut(TypedDict):
    """rules 是有几条规则在用。fixed 是部署时配好的平台运维群，不能改、不能删。

    bot 是 null 时没有问到消息服务，不表示机器人没了；usable 为 false 才是真的发不出去。
    """

    channel_uuid: UUID
    name: str
    kind: ChannelKind
    fixed: bool
    usable: bool
    bot: UsedBotOut | None
    people: list[MemberOut]
    addresses: list[str]
    locale: str
    rules: int
    last_sent_at: str | None
    error: str | None


class ChannelsOut(TypedDict):
    data: list[ChannelOut]
    total: int


class ChannelChoiceOut(TypedDict):
    channel_uuid: UUID
    name: str
    kind: ChannelKind
    fixed: bool
    usable: bool


class ChannelChoicesOut(TypedDict):
    data: list[ChannelChoiceOut]


class ChannelSavedOut(TypedDict):
    channel_uuid: UUID


class ChannelTestOut(TypedDict):
    error: str | None


class ChannelRoutes:
    def __init__(self, app: Monitoring) -> None:
        self._channels = app.channels
        self._messengers = app.messengers
        self.router = APIRouter(prefix=PREFIX, tags=["通知渠道"])
        add = self.router.add_api_route
        add("/channels", self.list, methods=["GET"])
        add("/channels", self.create, methods=["POST"], status_code=201)
        add("/channels/choices", self.choices, methods=["GET"])
        add("/channels/{channel_uuid}", self.update, methods=["PUT"])
        add("/channels/{channel_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/channels/{channel_uuid}/test", self.test, methods=["POST"])
        add("/bots", self.bots, methods=["GET"])
        add("/people", self.people, methods=["GET"])

    async def list(self, who: MemberDep) -> ChannelsOut:
        """不分页：一家企业的渠道数有上限。"""
        rows, uses = await self._channels.all(), await self._channels.uses()
        data = [_channel(x, uses.get(x.row.channel_uuid, 0)) for x in rows]
        return {"data": data, "total": len(data)}

    async def choices(self, who: MemberDep) -> ChannelChoicesOut:
        """规则里能选的通知对象，只有名字。"""
        return {
            "data": [
                {
                    "channel_uuid": x.row.channel_uuid,
                    "name": channel_title(x.row.name),
                    "kind": ChannelKind(x.row.kind),
                    "fixed": x.row.fixed,
                    "usable": x.usable,
                }
                for x in await self._channels.all()
            ]
        }

    async def create(self, who: MemberDep, body: ChannelIn) -> ChannelSavedOut:
        return {"channel_uuid": await self._channels.save(who, None, body.read())}

    async def update(self, who: MemberDep, channel_uuid: UUID, body: ChannelIn) -> ChannelSavedOut:
        """类型建好以后不能改。邮件只有平台告警配置能建。"""
        return {"channel_uuid": await self._channels.save(who, channel_uuid, body.read())}

    async def delete(self, who: MemberDep, channel_uuid: UUID) -> None:
        """还有规则在用也能删，那些规则不再向它发通知。"""
        await self._channels.delete(who, channel_uuid)

    async def test(self, who: MemberDep, channel_uuid: UUID) -> ChannelTestOut:
        return {"error": await self._channels.test(who, channel_uuid)}

    async def bots(
        self, who: MemberDep, kind: ChannelKind, q: Annotated[str, Query(max_length=50)] = ""
    ) -> GroupBotsOut:
        """本企业在消息服务里建好的机器人，最多 20 个，其余的按名称搜索。

        kind=bot 是群机器人，person 是能按人发的；open=false 是没有接入消息服务。
        """
        found, total = await self._channels.bots(kind, q)
        return {
            "open": self._messengers.open,
            "data": [
                {"uuid": b.uuid, "name": b.name or "", "channel_name": b.channel_name or ""}
                for b in found
            ],
            "total": total,
        }

    async def people(
        self, who: MemberDep, q: Annotated[str, Query(max_length=50)] = ""
    ) -> MembersOut:
        """按姓名、账号搜本企业的员工，最多 20 个；没写关键词时不列。"""
        found = await self._channels.people(q.strip())
        return {"data": [{"uid": p.uid, "name": p.name, "account": p.account} for p in found]}


def _channel(view: ChannelView, rules: int) -> ChannelOut:
    row, bot = view.row, view.bot
    return {
        "channel_uuid": row.channel_uuid,
        "name": channel_title(row.name),
        "kind": ChannelKind(row.kind),
        "fixed": row.fixed,
        "usable": view.usable,
        "bot": {
            "uuid": bot.uuid,
            "status": bot.status,
            "name": bot.name,
            "channel_name": bot.channel_name,
            "reason": bot.reason,
        }
        if bot
        else None,
        "people": [{"uid": p["uid"], "name": p["name"]} for p in row.people],
        "addresses": row.addresses,
        "locale": row.locale,
        "rules": rules,
        "last_sent_at": iso(row.last_sent_at) if row.last_sent_at else None,
        "error": row.problem,
    }
