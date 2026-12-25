from __future__ import annotations

import re
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import uuid7
from atlas_kmsclient import KmsClient, KmsError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from ..configs import ConfigService, Message
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound, Unavailable
from .messenger import MessengerService
from .model import Channel, ChannelKind
from .senders import Sender, SendFailed, bot_format_of

__all__ = ["OPS_CHANNEL", "ChannelIn", "ChannelService"]

OPS_CHANNEL = "运维群"
MAX_ADDRESSES = 20
MAX_PEOPLE = 100
_ADDRESS = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+\Z")


@dataclass(frozen=True)
class ChannelIn:
    name: str
    kind: ChannelKind
    url: str | None = None
    addresses: list[str] = field(default_factory=list)
    platform: str | None = None
    people: list[str] = field(default_factory=list)


class ChannelService:
    def __init__(
        self,
        sessions: Sessions,
        kms: KmsClient,
        sender: Sender,
        configs: ConfigService,
        messengers: MessengerService,
        *,
        kms_key: str,
    ) -> None:
        self._sessions = sessions
        self._kms = kms
        self._sender = sender
        self._configs = configs
        self._messengers = messengers
        self._kms_key = kms_key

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
        if data.kind is ChannelKind.BOT and not row.url_kms:
            raise Invalid("CHANNEL_INVALID", "请填写群机器人的地址")
        return await self._store(row)

    async def update(self, channel_uuid: UUID, data: ChannelIn) -> Channel:
        row = await self._changeable(channel_uuid)
        if row.kind != data.kind.value:
            raise Invalid("CHANNEL_INVALID", "渠道的类型不能改，请新建一个")
        await self._fill(row, data)
        return await self._store(row)

    async def delete(self, channel_uuid: UUID) -> None:
        row = await self._changeable(channel_uuid)
        if used := await self._configs.using_channel(channel_uuid):
            names = "、".join(used[:5])
            raise Conflict("CHANNEL_IN_USE", f"还有告警配置用着它：{names}", configs=used)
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
            raise Conflict("CHANNEL_FIXED", f"「{row.name}」由部署配置，不能在页面上改")
        return row

    async def _fill(self, row: Channel, data: ChannelIn) -> None:
        name = data.name.strip()
        if not name:
            raise Invalid("CHANNEL_INVALID", "请填写名称")
        row.name = name
        if data.kind is ChannelKind.MAIL:
            row.addresses = _addresses(data.addresses)
        elif data.kind is ChannelKind.PERSON:
            await self._fill_people(row, data)
        elif data.url:
            url = data.url.strip()
            found = bot_format_of(url)
            if found is None:
                raise Invalid(
                    "CHANNEL_INVALID", "地址不对：只支持飞书、钉钉、企业微信的群机器人，https 开头"
                )
            try:
                row.url_kms = await self._kms.encrypt(self._kms_key, url)
            except KmsError as exc:
                raise Unavailable("KMS_UNAVAILABLE", "密钥管理暂时不可用，请稍后再保存") from exc
            row.bot_format, row.url_hint = found.value, f"…{url[-4:]}"

    async def _fill_people(self, row: Channel, data: ChannelIn) -> None:
        platform = data.platform or row.platform or ""
        if not platform:
            raise Invalid("CHANNEL_INVALID", "请选择用哪个渠道通知")
        uids = list(dict.fromkeys(data.people))
        if not uids:
            raise Invalid("CHANNEL_INVALID", "请选择要通知的人")
        if len(uids) > MAX_PEOPLE:
            raise Invalid("CHANNEL_INVALID", f"最多 {MAX_PEOPLE} 个人，再多请用群机器人")
        await self._messengers.ready(platform)
        found = await self._messengers.people(uids)
        held = {p["uid"]: p["name"] for p in row.people or ()}
        if gone := [held.get(u, u) for u in uids if u not in found]:
            raise Invalid("CHANNEL_INVALID", f"不在用户中心里，或已停用：{'、'.join(gone[:3])}")
        row.platform = platform
        row.people = [{"uid": u, "name": found[u].name} for u in uids]

    async def _store(self, row: Channel) -> Channel:
        try:
            async with self._sessions() as s, s.begin():
                return await s.merge(row)
        except IntegrityError as exc:
            raise Conflict("NAME_TAKEN", f"已经有叫「{row.name}」的通知渠道") from exc


def _addresses(given: list[str]) -> list[str]:
    found = list(dict.fromkeys(a.strip() for a in given if a.strip()))
    if not found:
        raise Invalid("CHANNEL_INVALID", "请填写收件地址")
    if len(found) > MAX_ADDRESSES:
        raise Invalid("CHANNEL_INVALID", f"最多 {MAX_ADDRESSES} 个地址，再多请用邮件组")
    if wrong := [a for a in found if not _ADDRESS.match(a)]:
        raise Invalid("CHANNEL_INVALID", f"不是邮箱地址：{'、'.join(wrong[:3])}")
    return found
