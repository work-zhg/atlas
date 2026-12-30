from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import LOCALES, SOURCE_LOCALE, uuid7
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from ..configs import ConfigService, Message
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from .messenger import MessengerService
from .model import OPS_CHANNEL, Channel, ChannelKind, SystemAlerts
from .senders import Sender, SendFailed

__all__ = ["ChannelIn", "ChannelService", "chosen_people"]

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
    locale: str = SOURCE_LOCALE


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
            raise Invalid("CHANNEL_INVALID", t("channel.kindFixed"))
        await self._fill(row, data)
        return await self._store(row)

    async def delete(self, channel_uuid: UUID) -> None:
        row = await self._changeable(channel_uuid)
        if used := await self._configs.using_channel(channel_uuid):
            raise Conflict("CHANNEL_IN_USE", t("channel.inUse", names=used[:5]), configs=used)
        async with self._sessions() as s, s.begin():
            await s.delete(row)

    async def test(self, channel_uuid: UUID, who: str) -> str | None:
        row = await self._get(channel_uuid)
        try:
            text = t("test.body", who=who)
            await self._sender.send(row, Message(t("test.title"), text), f"test:{uuid7()}")
        except SendFailed as exc:
            return exc.reason
        return None

    async def _get(self, channel_uuid: UUID) -> Channel:
        async with self._sessions() as s:
            row = await s.scalar(select(Channel).where(Channel.channel_uuid == channel_uuid))
        if row is None:
            raise NotFound("CHANNEL_NOT_FOUND", t("channel.missing"))
        return row

    async def _changeable(self, channel_uuid: UUID) -> Channel:
        row = await self._get(channel_uuid)
        if row.fixed:
            raise Conflict("CHANNEL_FIXED", t("channel.fixed", channel=row.name))
        return row

    async def _fill(self, row: Channel, data: ChannelIn) -> None:
        name = data.name.strip()
        if not name:
            raise Invalid("CHANNEL_INVALID", t("channel.enterName"))
        if data.locale not in LOCALES:
            raise Invalid("CHANNEL_INVALID", t("channel.badLocale", value=data.locale))
        row.name, row.system_alerts, row.locale = name, data.system_alerts.value, data.locale
        if data.kind is ChannelKind.MAIL:
            row.addresses = _addresses(data.addresses)
        elif data.kind is ChannelKind.PERSON:
            await self._fill_people(row, data)
        elif data.bot_uuid is not None or not row.url_kms:
            await self._pick(row, data)
            row.url_kms, row.bot_format, row.url_hint = None, None, ""

    async def _pick(self, row: Channel, data: ChannelIn) -> None:
        if data.bot_uuid is None:
            raise Invalid("CHANNEL_INVALID", t("channel.chooseBot"))
        if data.bot_uuid != row.bot_uuid:
            await self._messengers.ready(data.bot_uuid, data.kind)
        row.bot_uuid = data.bot_uuid

    async def _fill_people(self, row: Channel, data: ChannelIn) -> None:
        await self._pick(row, data)
        row.people = await chosen_people(self._messengers, data.people, row.people or ())

    async def _store(self, row: Channel) -> Channel:
        try:
            async with self._sessions() as s, s.begin():
                return await s.merge(row)
        except IntegrityError as exc:
            raise Conflict("NAME_TAKEN", t("channel.nameTaken", channel=row.name)) from exc


async def chosen_people(
    messengers: MessengerService, chosen: Sequence[str], now: Sequence[Mapping[str, str]]
) -> list[dict[str, str]]:
    uids = list(dict.fromkeys(chosen))
    if not uids:
        raise Invalid("CHANNEL_INVALID", t("channel.choosePeople"))
    if len(uids) > MAX_PEOPLE:
        raise Invalid("CHANNEL_INVALID", t("channel.tooManyPeople", count=MAX_PEOPLE))
    found = await messengers.people(uids)
    held = {p["uid"]: p["name"] for p in now}
    if gone := [held.get(u, u) for u in uids if u not in found]:
        raise Invalid("CHANNEL_INVALID", t("channel.peopleGone", gone=list(gone[:3])))
    return [{"uid": u, "name": found[u].name} for u in uids]


def _addresses(given: list[str]) -> list[str]:
    found = list(dict.fromkeys(a.strip() for a in given if a.strip()))
    if not found:
        raise Invalid("CHANNEL_INVALID", t("channel.enterAddresses"))
    if len(found) > MAX_ADDRESSES:
        raise Invalid("CHANNEL_INVALID", t("channel.tooManyAddresses", count=MAX_ADDRESSES))
    if wrong := [a for a in found if not _ADDRESS.match(a)]:
        raise Invalid("CHANNEL_INVALID", t("channel.badAddress", wrong=list(wrong[:3])))
    return found
