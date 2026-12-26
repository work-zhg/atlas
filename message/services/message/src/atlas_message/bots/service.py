from __future__ import annotations

from collections.abc import Collection, Mapping
from uuid import UUID

from atlas_base import uuid7
from atlas_notices import Notices
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..channels import (
    ChannelAdapter,
    ChannelRegistry,
    ChannelUnavailable,
    Credential,
    CredentialRejected,
)
from ..errors import Conflict, Invalid, NotFound, Unavailable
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

    async def get(self, bot_uuid: UUID, *, system: str | None = None, lock: bool = False) -> Bot:
        stmt = select(Bot).where(Bot.bot_uuid == bot_uuid)
        if system is not None:
            stmt = stmt.where(Bot.owner_system == system)
        bot = await self._session.scalar(stmt.with_for_update() if lock else stmt)
        if bot is None:
            raise NotFound("BOT_NOT_FOUND", "机器人不存在")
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
    ) -> tuple[list[Bot], int]:
        where: list[ColumnElement[bool]] = []
        if q.strip():
            where.append(Bot.name.icontains(q.strip(), autoescape=True))
        if system:
            where.append(Bot.owner_system == system)
        if channel:
            where.append(Bot.channel == channel)
        total = await self._session.scalar(select(func.count()).select_from(Bot).where(*where)) or 0
        rows = await self._session.scalars(
            select(Bot).where(*where).order_by(Bot.id.desc()).limit(size).offset((page - 1) * size)
        )
        return list(rows), int(total)

    async def create(
        self,
        system: str,
        *,
        channel: str,
        name: str,
        fields: Mapping[str, str],
        by: str,
        options: Mapping[str, str] | None = None,
        bot_uuid: UUID | None = None,
    ) -> Bot:
        adapter = self._channels.get(channel)
        credential = await self._verified(adapter, fields)
        bot = Bot(
            bot_uuid=bot_uuid or uuid7(),
            owner_system=system,
            channel=channel,
            name=name.strip(),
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
            raise Conflict(
                "BOT_EXISTS", f"该{adapter.spec.name}机器人已被添加，一个机器人只能添加一次"
            ) from exc
        self._notices.after_commit(self._session, BOTS_CHANGED)
        return bot

    async def replace_credential(
        self, bot_uuid: UUID, fields: Mapping[str, str], *, system: str | None
    ) -> Bot:
        bot = await self.get(bot_uuid, system=system)
        adapter = self._channels.get(bot.channel)
        credential = await self._verified(adapter, fields)
        if adapter.external_id(credential) != bot.external_id:
            raise Invalid(
                "CREDENTIAL_OTHER_BOT", "凭据属于另一个机器人，如需更换机器人，请删除后重新添加"
            )
        bot.credential_kms = await self._vault.seal(credential)
        if bot.status == BotStatus.INVALID:
            await self._move(bot, BotStatus.READY, None)
        self._notices.after_commit(self._session, BOTS_CHANGED)
        return bot

    async def set_options(self, bot_uuid: UUID, options: Mapping[str, str], *, system: str) -> Bot:
        bot = await self.get(bot_uuid, system=system)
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
            raise Unavailable("KMS_UNAVAILABLE", "密钥管理服务暂时无法访问，请稍后重试")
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

    async def delete(self, bot_uuid: UUID, *, system: str) -> None:
        bot = await self.get(bot_uuid, system=system)
        await self._session.delete(bot)
        await self._session.flush()
        self._notices.after_commit(self._session, BOTS_CHANGED)

    async def _move(self, bot: Bot, status: BotStatus, reason: str | None) -> None:
        bot.status, bot.reason = status, reason
        await self._session.flush()
        await self._sink.changed(bot)
        self._notices.after_commit(self._session, BOTS_CHANGED)

    async def _verified(self, adapter: ChannelAdapter, fields: Mapping[str, str]) -> Credential:
        credential: dict[str, str] = {}
        for f in adapter.spec.fields:
            value = str(fields.get(f.code) or "").strip()
            if not value:
                raise Invalid("CREDENTIAL_FIELD_REQUIRED", f"请填写 {f.label}", field=f.code)
            credential[f.code] = value
        try:
            await adapter.verify(credential)
        except CredentialRejected as exc:
            raise Invalid("CREDENTIAL_REJECTED", str(exc)) from exc
        except ChannelUnavailable as exc:
            raise Unavailable(
                "CHANNEL_UNAVAILABLE",
                f"{adapter.spec.name}暂时无法访问，请稍后重试",
                public=True,
            ) from exc
        return credential


def _chosen(adapter: ChannelAdapter, options: Mapping[str, str]) -> dict[str, str]:
    given = {o.code: str(options.get(o.code) or "").strip() for o in adapter.spec.options}
    return {code: value for code, value in given.items() if value}
