from __future__ import annotations

from collections.abc import Collection, Mapping
from uuid import UUID

from atlas_base import said, uuid7
from atlas_notices import Notices
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..channels import (
    ChannelAdapter,
    ChannelKind,
    ChannelRegistry,
    ChannelUnavailable,
    Credential,
    CredentialRejected,
)
from ..errors import Conflict, Invalid, NotFound, Unavailable
from ..i18n import t
from ..notices import BOTS_CHANGED
from .model import Bot, BotStatus
from .ports import StateSink
from .vault import CredentialVault

__all__ = ["BotService"]


class BotService:
    def __init__(
        self,
        session: AsyncSession,
        channels: ChannelRegistry,
        vault: CredentialVault,
        sink: StateSink,
        notices: Notices,
    ) -> None:
        self._session = session
        self._channels = channels
        self._vault = vault
        self._sink = sink
        self._notices = notices

    async def get(self, bot_uuid: UUID, *, lock: bool = False) -> Bot:
        stmt = select(Bot).where(Bot.bot_uuid == bot_uuid)
        bot = await self._session.scalar(stmt.with_for_update() if lock else stmt)
        if bot is None:
            raise NotFound("BOT_NOT_FOUND", t("bot.missing"))
        return bot

    async def many(self, system: str, bot_uuids: Collection[UUID]) -> list[Bot]:
        if not bot_uuids:
            return []
        return list(
            await self._session.scalars(
                select(Bot).where(Bot.owner_system == system, Bot.bot_uuid.in_(list(bot_uuids)))
            )
        )

    async def page(
        self,
        *,
        page: int,
        size: int,
        q: str = "",
        system: str | None = None,
        channel: str | None = None,
        kind: ChannelKind | None = None,
    ) -> tuple[list[Bot], int]:
        where: list[ColumnElement[bool]] = []
        if system:
            where.append(Bot.owner_system == system)
        if channel:
            where.append(Bot.channel == channel)
        if kind:
            where.append(Bot.channel.in_(self._channels.codes(kind)))
        return await self._page(where, page=page, size=size, q=q)

    async def _page(
        self, where: list[ColumnElement[bool]], *, page: int, size: int, q: str
    ) -> tuple[list[Bot], int]:
        if q.strip():
            where.append(Bot.name.icontains(q.strip(), autoescape=True))
        total = await self._session.scalar(select(func.count()).select_from(Bot).where(*where)) or 0
        rows = await self._session.scalars(
            select(Bot).where(*where).order_by(Bot.id.desc()).limit(size).offset((page - 1) * size)
        )
        return list(rows), int(total)

    async def selectable(
        self, system: str, *, kind: ChannelKind, channel: str | None, q: str, page: int, size: int
    ) -> tuple[list[Bot], int]:
        where: list[ColumnElement[bool]] = [
            Bot.owner_system == system,
            Bot.status == BotStatus.READY.value,
            Bot.channel.in_(self._channels.codes(kind)),
        ]
        if channel:
            where.append(Bot.channel == channel)
        return await self._page(where, page=page, size=size, q=q)

    async def create(
        self,
        system: str,
        *,
        channel: str,
        name: str,
        fields: Mapping[str, str],
        by: str,
        options: Mapping[str, str] | None = None,
    ) -> Bot:
        adapter = self._channels.get(channel)
        credential = await self._verified(adapter, fields)
        bot = Bot(
            bot_uuid=uuid7(),
            owner_system=system,
            channel=channel,
            name=_named(name),
            external_id=adapter.external_id(credential),
            credential_kms=await self._vault.seal(credential),
            status=BotStatus.READY.value,
            options=_chosen(adapter, options or {}),
            created_by=by,
        )
        try:
            async with self._session.begin_nested():
                self._session.add(bot)
        except IntegrityError as exc:
            raise _exists() from exc
        self._notices.after_commit(self._session, BOTS_CHANGED)
        return bot

    async def replace_credential(self, bot_uuid: UUID, fields: Mapping[str, str]) -> Bot:
        bot = await self.get(bot_uuid)
        adapter = self._channels.get(bot.channel)
        credential = await self._verified(adapter, fields)
        external = adapter.external_id(credential)
        if external != bot.external_id and adapter.spec.kind == "app":
            raise Invalid("CREDENTIAL_OTHER_BOT", t("bot.otherCredential"))
        try:
            async with self._session.begin_nested():
                bot.external_id = external
        except IntegrityError as exc:
            raise _exists() from exc
        bot.credential_kms = await self._vault.seal(credential)
        if bot.status == BotStatus.INVALID:
            await self._move(bot, BotStatus.READY, None)
        self._notices.after_commit(self._session, BOTS_CHANGED)
        return bot

    async def edit(self, bot_uuid: UUID, *, name: str, options: Mapping[str, str]) -> Bot:
        bot = await self.get(bot_uuid)
        bot.name = _named(name)
        bot.options = _chosen(self._channels.get(bot.channel), options)
        return bot

    async def disable(self, bot: Bot, reason: str) -> None:
        if bot.status != BotStatus.DISABLED:
            await self._move(bot, BotStatus.DISABLED, reason)

    async def enable(self, bot: Bot) -> None:
        if bot.status == BotStatus.READY:
            return
        credential = await self._vault.open(bot)
        if credential is None:
            raise Unavailable("KMS_UNAVAILABLE", t("bot.kmsUnavailable"))
        await self._verified(self._channels.get(bot.channel), credential)
        await self._move(bot, BotStatus.READY, None)

    async def mark_invalid(self, bot_uuid: UUID, sealed: str, reason: str) -> None:
        bot = await self._session.scalar(
            select(Bot)
            .where(Bot.bot_uuid == bot_uuid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if bot is None or not bot.usable or bot.credential_kms != sealed:
            return
        await self._move(bot, BotStatus.INVALID, reason)

    async def delete(self, bot_uuid: UUID) -> None:
        bot = await self.get(bot_uuid)
        await self._session.delete(bot)
        await self._session.flush()
        self._notices.after_commit(self._session, BOTS_CHANGED)

    async def _move(self, bot: Bot, status: BotStatus, reason: str | None) -> None:
        bot.status, bot.problem = status, reason
        await self._session.flush()
        await self._sink.changed(bot)
        self._notices.after_commit(self._session, BOTS_CHANGED)

    async def _verified(self, adapter: ChannelAdapter, fields: Mapping[str, str]) -> Credential:
        credential: dict[str, str] = {}
        for f in adapter.spec.fields:
            value = str(fields.get(f.code) or "").strip()
            if not value and not f.required:
                continue
            if not value:
                raise Invalid(
                    "CREDENTIAL_FIELD_REQUIRED", t("bot.enterField", label=f.label), field=f.code
                )
            credential[f.code] = value
        try:
            await adapter.verify(credential)
        except CredentialRejected as exc:
            raise Invalid("CREDENTIAL_REJECTED", said(exc)) from exc
        except ChannelUnavailable as exc:
            raise Unavailable(
                "CHANNEL_UNAVAILABLE",
                t("bot.channelUnavailable", channel=adapter.spec.name),
                public=True,
            ) from exc
        return credential


def _exists() -> Conflict:
    return Conflict("BOT_EXISTS", t("bot.exists"))


def _named(name: str) -> str:
    found = name.strip()
    if not found:
        raise Invalid("BOT_NAME_REQUIRED", t("bot.enterName"))
    return found


def _chosen(adapter: ChannelAdapter, options: Mapping[str, str]) -> dict[str, str]:
    given = {o.code: str(options.get(o.code) or "").strip() for o in adapter.spec.options}
    return {code: value for code, value in given.items() if value}
