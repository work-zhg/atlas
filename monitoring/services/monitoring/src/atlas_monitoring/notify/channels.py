from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import LOCALES
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Member
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..rules import Rule
from ..rules.live import live_rules
from ..settings import MonitoringSettings
from .message import Words
from .messenger import BotView, MessengerService, Person
from .model import OPS_CHANNEL, Channel, ChannelKind
from .senders import Sender, SendFailed

__all__ = ["ChannelDraft", "ChannelService", "ChannelView", "add_fixed"]

MAX_ADDRESSES = 20
MAX_PEOPLE = 100
_ADDRESS = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+\Z")


@dataclass(frozen=True)
class ChannelDraft:
    name: str
    kind: ChannelKind
    bot_uuid: UUID | None = None
    people: list[str] = field(default_factory=list)
    addresses: list[str] = field(default_factory=list)
    locale: str = ""


@dataclass(frozen=True)
class ChannelView:
    row: Channel
    bot: BotView | None

    @property
    def usable(self) -> bool:
        if self.row.fixed or self.row.kind == ChannelKind.MAIL.value:
            return True
        return self.row.bot_uuid is not None and (self.bot is None or self.bot.status == "ready")


async def add_fixed(s: AsyncSession) -> UUID:
    row = await s.scalar(select(Channel).where(Channel.fixed.is_(True)))
    if row is None:
        row = Channel(
            name=OPS_CHANNEL,
            kind=ChannelKind.BOT.value,
            fixed=True,
            updated_by="",
            people=[],
            addresses=[],
        )
        s.add(row)
        await s.flush()
    return row.channel_uuid


class ChannelService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        messengers: MessengerService,
        sender: Sender,
        settings: MonitoringSettings,
        key: Callable[[], str],
    ) -> None:
        self._sessions = sessions
        self._messengers = messengers
        self._sender = sender
        self._settings = settings
        self._key = key

    async def all(self) -> list[ChannelView]:
        async with self._sessions() as s:
            rows = [*await s.scalars(select(Channel).order_by(Channel.fixed.desc(), Channel.id))]
        bots = await self._messengers.views({r.bot_uuid for r in rows if r.bot_uuid})
        return [ChannelView(r, bots.get(r.bot_uuid) if r.bot_uuid else None) for r in rows]

    async def uses(self) -> Mapping[UUID, int]:
        async with self._sessions() as s:
            rules = [*await s.scalars(select(Rule))]
            live = await live_rules(s, [r.rule_uuid for r in rules])
        found: Counter[UUID] = Counter()
        for rule in rules:
            now = live.get(rule.rule_uuid)
            both = (now.definition if now else None, rule.draft_definition)
            found.update({c for d in both if d for c in d.channels})
        return found

    async def save(self, who: Member, channel_uuid: UUID | None, given: ChannelDraft) -> UUID:
        who.must_configure()
        name = given.name.strip()
        if not name:
            raise Invalid("CHANNEL_INVALID", t("channel.enterName"))
        locale = given.locale or next(iter(LOCALES))
        if locale not in LOCALES:
            raise Invalid("CHANNEL_INVALID", t("channel.badLocale", value=locale))
        held = await self._held(channel_uuid)
        if held is not None and held.kind != given.kind.value:
            raise Invalid("CHANNEL_INVALID", t("channel.kindFixed"))
        addresses, people = await self._receivers(who, given, held)
        async with self._sessions() as s, s.begin():
            row = await self._open(s, channel_uuid, name)
            row.name, row.kind, row.locale = name, given.kind.value, locale
            row.bot_uuid = None if given.kind is ChannelKind.MAIL else given.bot_uuid
            row.people, row.addresses = people, addresses
            row.updated_by, row.failures, row.problem = who.name, 0, None
        return row.channel_uuid

    async def _receivers(
        self, who: Member, given: ChannelDraft, held: Channel | None
    ) -> tuple[list[str], list[dict[str, str]]]:
        if given.kind is ChannelKind.MAIL:
            if not who.platform:
                raise Invalid("CHANNEL_INVALID", t("channel.mailPlatformOnly"))
            return _addresses(given.addresses), []
        if given.bot_uuid is None:
            raise Invalid("CHANNEL_INVALID", t("channel.chooseBot"))
        if held is None or held.bot_uuid != given.bot_uuid:
            await self._messengers.ready(given.bot_uuid, given.kind)
        if given.kind is not ChannelKind.PERSON:
            return [], []
        return [], await self._people(given.people, held.people if held else [])

    async def _people(
        self, chosen: Sequence[str], now: Sequence[Mapping[str, str]]
    ) -> list[dict[str, str]]:
        uids = list(dict.fromkeys(chosen))
        if not uids:
            raise Invalid("CHANNEL_INVALID", t("channel.choosePeople"))
        if len(uids) > MAX_PEOPLE:
            raise Invalid("CHANNEL_INVALID", t("channel.tooManyPeople", count=MAX_PEOPLE))
        found = await self._messengers.people(uids)
        held = {p["uid"]: p["name"] for p in now}
        if gone := [held.get(u, u) for u in uids if u not in found]:
            raise Invalid("CHANNEL_INVALID", t("channel.peopleGone", gone=gone[:3]))
        return [{"uid": u, "name": found[u].name} for u in uids]

    async def _held(self, channel_uuid: UUID | None) -> Channel | None:
        if channel_uuid is None:
            return None
        async with self._sessions() as s:
            return _changeable(await _find(s, channel_uuid))

    async def _open(self, s: AsyncSession, channel_uuid: UUID | None, name: str) -> Channel:
        taken = select(Channel.id).where(Channel.name == name)
        if channel_uuid is not None:
            taken = taken.where(Channel.channel_uuid != channel_uuid)
        if await s.scalar(taken) is not None:
            raise Conflict("NAME_TAKEN", t("channel.nameTaken", channel=name))
        if channel_uuid is not None:
            return _changeable(await _find(s, channel_uuid, lock=True))
        most = self._settings.biz_max_channels
        own = select(func.count()).select_from(Channel).where(Channel.fixed.is_(False))
        if (await s.scalar(own) or 0) >= most:
            raise Conflict("CHANNELS_FULL", t("channel.full", count=most))
        row = Channel()
        s.add(row)
        return row

    async def delete(self, who: Member, channel_uuid: UUID) -> None:
        who.must_configure()
        async with self._sessions() as s, s.begin():
            await s.delete(_changeable(await _find(s, channel_uuid, lock=True)))

    async def test(self, who: Member, channel_uuid: UUID) -> str | None:
        who.must_configure()
        async with self._sessions() as s:
            row = await _find(s, channel_uuid)
        said = Words(t("test.title"), t("test.body", who=who.name))
        try:
            await self._sender.send(row, said, self._key())
        except SendFailed as exc:
            return exc.reason
        return None

    async def bots(self, kind: ChannelKind, q: str) -> tuple[list[BotView], int]:
        if not self._messengers.open or kind is ChannelKind.MAIL:
            return [], 0
        return await self._messengers.selectable(kind, q)

    async def people(self, q: str) -> list[Person]:
        return await self._messengers.search(q) if q else []


async def _find(s: AsyncSession, channel_uuid: UUID, *, lock: bool = False) -> Channel:
    stmt = select(Channel).where(Channel.channel_uuid == channel_uuid)
    row = await s.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFound("CHANNEL_NOT_FOUND", t("channel.missing"))
    return row


def _changeable(row: Channel) -> Channel:
    if row.fixed:
        raise Conflict("CHANNEL_FIXED", t("channel.fixed", channel=t("channel.ops")))
    return row


def _addresses(given: Sequence[str]) -> list[str]:
    found = list(dict.fromkeys(a.strip() for a in given if a.strip()))
    if not found:
        raise Invalid("CHANNEL_INVALID", t("channel.enterAddresses"))
    if len(found) > MAX_ADDRESSES:
        raise Invalid("CHANNEL_INVALID", t("channel.tooManyAddresses", count=MAX_ADDRESSES))
    if wrong := [a for a in found if not _ADDRESS.match(a)]:
        raise Invalid("CHANNEL_INVALID", t("channel.badAddress", wrong=wrong[:3]))
    return found
