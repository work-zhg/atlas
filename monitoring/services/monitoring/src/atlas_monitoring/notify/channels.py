from __future__ import annotations

import re
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from ..configs import ConfigService, Message
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from .messenger import MessengerService
from .model import Channel, ChannelKind, SystemAlerts
from .senders import Sender, SendFailed

__all__ = ["OPS_CHANNEL", "ChannelIn", "ChannelService"]

OPS_CHANNEL = "运维群"
MAX_ADDRESSES = 20
MAX_PEOPLE = 100
_ADDRESS = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+\Z")


@dataclass(frozen=True)
class ChannelIn:
    name: str
    kind: ChannelKind
    addresses: list[str] = field(default_factory=list)
    bot_uuid: UUID | None = None
    people: list[str] = field(default_factory=list)
    system_alerts: SystemAlerts = SystemAlerts.NONE


class ChannelService:
    def __init__(
        self,
        sessions: Sessions,
        sender: Sender,
        configs: ConfigService,
        messengers: MessengerService,
    ) -> None:
        self._sessions = sessions
        self._sender = sender
        self._configs = configs
        self._messengers = messengers

    async def ensure_fixed(self) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                insert(Channel)
                .values(name=OPS_CHANNEL, kind=ChannelKind.BOT.value, fixed=True)
                .on_conflict_do_nothing(index_elements=[Channel.name])
            )

    async def all(self) -> list[Channel]:
        async with self._sessions() as s:
            return [*await s.scalars(select(Channel).order_by(Channel.fixed.desc(), Channel.id))]

    async def ids(self) -> set[UUID]:
        return {c.channel_uuid for c in await self.all()}

    async def create(self, data: ChannelIn) -> Channel:
        row = Channel(name="", kind=data.kind.value)
        await self._fill(row, data)
        return await self._store(row)

    async def update(self, channel_uuid: UUID, data: ChannelIn) -> Channel:
        row = await self._changeable(channel_uuid)
        if row.kind != data.kind.value:
            raise Invalid("CHANNEL_INVALID", "渠道类型不支持修改，请新建渠道")
        await self._fill(row, data)
        return await self._store(row)

    async def delete(self, channel_uuid: UUID) -> None:
        row = await self._changeable(channel_uuid)
        if used := await self._configs.using_channel(channel_uuid):
            names = "、".join(used[:5])
            raise Conflict("CHANNEL_IN_USE", f"正在被告警规则使用：{names}", configs=used)
        async with self._sessions() as s, s.begin():
            await s.delete(row)

    async def test(self, channel_uuid: UUID, who: str) -> str | None:
        row = await self._get(channel_uuid)
        try:
            text = f"{who} 在监控告警平台上点了「发送测试」，收到就说明配好了。"
            await self._sender.send(row, Message("【测试】通知渠道", text), f"test:{uuid7()}")
        except SendFailed as exc:
            return exc.reason
        return None

    async def _get(self, channel_uuid: UUID) -> Channel:
        async with self._sessions() as s:
            row = await s.scalar(select(Channel).where(Channel.channel_uuid == channel_uuid))
        if row is None:
            raise NotFound("CHANNEL_NOT_FOUND", "通知渠道不存在")
        return row

    async def _changeable(self, channel_uuid: UUID) -> Channel:
        row = await self._get(channel_uuid)
        if row.fixed:
            raise Conflict("CHANNEL_FIXED", f"「{row.name}」由部署配置，不支持修改")
        return row

    async def _fill(self, row: Channel, data: ChannelIn) -> None:
        name = data.name.strip()
        if not name:
            raise Invalid("CHANNEL_INVALID", "请输入名称")
        row.name, row.system_alerts = name, data.system_alerts.value
        if data.kind is ChannelKind.MAIL:
            row.addresses = _addresses(data.addresses)
        elif data.kind is ChannelKind.PERSON:
            await self._fill_people(row, data)
        elif data.bot_uuid is not None or not row.url_kms:
            await self._pick(row, data)
            row.url_kms, row.bot_format, row.url_hint = None, None, ""

    async def _pick(self, row: Channel, data: ChannelIn) -> None:
        if data.bot_uuid is None:
            raise Invalid("CHANNEL_INVALID", "请选择机器人")
        if data.bot_uuid != row.bot_uuid:
            await self._messengers.ready(data.bot_uuid, data.kind)
        row.bot_uuid = data.bot_uuid

    async def _fill_people(self, row: Channel, data: ChannelIn) -> None:
        await self._pick(row, data)
        uids = list(dict.fromkeys(data.people))
        if not uids:
            raise Invalid("CHANNEL_INVALID", "请选择接收人")
        if len(uids) > MAX_PEOPLE:
            raise Invalid("CHANNEL_INVALID", f"最多 {MAX_PEOPLE} 人，超出请使用群机器人")
        found = await self._messengers.people(uids)
        held = {p["uid"]: p["name"] for p in row.people or ()}
        if gone := [held.get(u, u) for u in uids if u not in found]:
            raise Invalid("CHANNEL_INVALID", f"用户不存在或已停用：{'、'.join(gone[:3])}")
        row.people = [{"uid": u, "name": found[u].name} for u in uids]

    async def _store(self, row: Channel) -> Channel:
        try:
            async with self._sessions() as s, s.begin():
                return await s.merge(row)
        except IntegrityError as exc:
            raise Conflict("NAME_TAKEN", f"通知渠道「{row.name}」已存在") from exc


def _addresses(given: list[str]) -> list[str]:
    found = list(dict.fromkeys(a.strip() for a in given if a.strip()))
    if not found:
        raise Invalid("CHANNEL_INVALID", "请输入收件地址")
    if len(found) > MAX_ADDRESSES:
        raise Invalid("CHANNEL_INVALID", f"最多 {MAX_ADDRESSES} 个地址，超出请使用邮件组")
    if wrong := [a for a in found if not _ADDRESS.match(a)]:
        raise Invalid("CHANNEL_INVALID", f"邮箱地址格式错误：{'、'.join(wrong[:3])}")
    return found
