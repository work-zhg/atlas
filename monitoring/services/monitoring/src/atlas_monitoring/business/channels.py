from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import LOCALES
from atlas_tenancy import TenantScope
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..configs import Message
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..notify import (
    BotSender,
    BotView,
    ChannelKind,
    MessengerService,
    Person,
    Recipients,
    SendFailed,
    chosen_people,
)
from ..settings import MonitoringSettings
from .access import Member
from .definition import RuleDef
from .evaluate import live_rules
from .model import BizChannel, Rule
from .sources import SourceService

__all__ = ["ChannelDraft", "ChannelView", "TenantChannels"]

NAME_MAX = 60


@dataclass(frozen=True)
class ChannelDraft:
    name: str
    kind: ChannelKind
    bot_uuid: UUID
    people: list[str] = field(default_factory=list)
    locale: str = ""


@dataclass(frozen=True)
class ChannelView:
    row: BizChannel
    bot: BotView | None

    @property
    def usable(self) -> bool:
        return self.bot is None or self.bot.status == "ready"


class TenantChannels:
    def __init__(
        self,
        sessions: Sessions,
        *,
        messengers: MessengerService,
        sender: BotSender,
        settings: MonitoringSettings,
        key: Callable[[], str],
    ) -> None:
        self._sessions = sessions
        self._messengers = messengers
        self._sender = sender
        self._settings = settings
        self._key = key

    def _own(self) -> MessengerService:
        return self._messengers.acting(TenantScope.require())

    async def all(self) -> list[ChannelView]:
        async with self._sessions() as s:
            rows = [*await s.scalars(select(BizChannel).order_by(BizChannel.id))]
        bots = await self._own().views({r.bot_uuid for r in rows})
        return [ChannelView(r, bots.get(r.bot_uuid)) for r in rows]

    async def uses(self) -> Mapping[UUID, int]:
        async with self._sessions() as s:
            rules = [*await s.scalars(select(Rule))]
            live = {
                x.rule_uuid: x.definition for x in await live_rules(s, [r.rule_uuid for r in rules])
            }
        found: Counter[UUID] = Counter()
        for rule in rules:
            draft = RuleDef.model_validate(rule.draft) if rule.draft else None
            both = (live.get(rule.rule_uuid), draft)
            found.update({c for d in both if d for c in d.channels})
        return found

    async def save(self, who: Member, channel_uuid: UUID | None, given: ChannelDraft) -> UUID:
        who.must_manage_channels()
        name = given.name.strip()
        if not name:
            raise Invalid("CHANNEL_INVALID", t("channel.enterName"))
        locale = given.locale or next(iter(LOCALES))
        if locale not in LOCALES:
            raise Invalid("CHANNEL_INVALID", t("channel.badLocale", value=locale))
        if given.kind is ChannelKind.MAIL:
            raise Invalid("CHANNEL_INVALID", t("business.noMail"))
        held = await self._held(channel_uuid)
        if held is None or held.bot_uuid != given.bot_uuid:
            await self._own().ready(given.bot_uuid, given.kind)
        people: list[dict[str, str]] = []
        if given.kind is ChannelKind.PERSON:
            before = held.people if held else []
            people = await chosen_people(self._own(), given.people, before)
        async with self._sessions() as s, s.begin():
            await SourceService.lock(s)
            row = await self._open(s, channel_uuid, name)
            if channel_uuid is not None and row.kind != given.kind.value:
                raise Invalid("CHANNEL_INVALID", t("channel.kindFixed"))
            row.name, row.kind, row.locale = name, given.kind.value, locale
            row.bot_uuid, row.people = given.bot_uuid, people
            row.updated_by, row.failures, row.problem = who.name, 0, None
        return row.channel_uuid

    async def _held(self, channel_uuid: UUID | None) -> BizChannel | None:
        if channel_uuid is None:
            return None
        async with self._sessions() as s:
            return await _find(s, channel_uuid)

    async def _open(self, s: AsyncSession, channel_uuid: UUID | None, name: str) -> BizChannel:
        taken = select(BizChannel.id).where(BizChannel.name == name)
        if channel_uuid is not None:
            taken = taken.where(BizChannel.channel_uuid != channel_uuid)
        if await s.scalar(taken) is not None:
            raise Conflict("NAME_TAKEN", t("channel.nameTaken", channel=name))
        if channel_uuid is not None:
            return await _find(s, channel_uuid, lock=True)
        most = self._settings.biz_max_channels
        if (await s.scalar(select(func.count()).select_from(BizChannel)) or 0) >= most:
            raise Conflict("CHANNELS_FULL", t("business.channelsFull", count=most))
        row = BizChannel()
        s.add(row)
        return row

    async def delete(self, who: Member, channel_uuid: UUID) -> None:
        who.must_manage_channels()
        async with self._sessions() as s, s.begin():
            await s.delete(await _find(s, channel_uuid, lock=True))

    async def test(self, who: Member, channel_uuid: UUID) -> str | None:
        who.must_manage_channels()
        async with self._sessions() as s:
            row = await _find(s, channel_uuid)
        message = Message(t("test.title"), t("business.testBody", who=who.name))
        try:
            await self.send(row, message, self._key())
        except SendFailed as exc:
            return exc.reason
        return None

    async def send(self, channel: BizChannel, message: Message, key: str) -> None:
        names = {p["uid"]: p["name"] for p in channel.people}
        to = Recipients(channel.bot_uuid, names, channel.locale)
        await self._sender.send(self._own(), to, message, key)

    async def bots(self, kind: ChannelKind, q: str) -> tuple[list[BotView], int]:
        if not self._messengers.open or kind is ChannelKind.MAIL:
            return [], 0
        return await self._own().selectable(kind, q)

    async def people(self, q: str) -> list[Person]:
        return await self._own().search(q) if q else []


async def _find(s: AsyncSession, channel_uuid: UUID, *, lock: bool = False) -> BizChannel:
    stmt = select(BizChannel).where(BizChannel.channel_uuid == channel_uuid)
    row = await s.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFound("CHANNEL_NOT_FOUND", t("channel.missing"))
    return row
