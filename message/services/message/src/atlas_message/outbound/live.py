from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..bots import Bot, CredentialVault
from ..channels import ChannelRegistry, SendOutcome
from ..errors import NotFound
from ..i18n import t
from ..inbound.model import Chat
from .fitting import split_text
from .model import Live, LiveStatus

__all__ = ["LiveMessages", "LiveState"]

_SLOW_DOWN = 3


@dataclass(frozen=True)
class LiveState:
    live: bool
    wait_s: float = 0.0


_OFF = LiveState(False)


class LiveMessages:
    def __init__(
        self, session: AsyncSession, channels: ChannelRegistry, vault: CredentialVault
    ) -> None:
        self._session = session
        self._channels = channels
        self._vault = vault

    async def write(self, system: str, client_id: str, chat_uuid: UUID, text: str) -> LiveState:
        found = (
            await self._session.execute(
                select(Chat, Bot)
                .join(Bot, Bot.bot_uuid == Chat.bot_uuid)
                .where(Chat.chat_uuid == chat_uuid, Bot.owner_system == system)
            )
        ).one_or_none()
        if found is None:
            raise NotFound("CHAT_NOT_FOUND", t("chat.missing"), chat_id=str(chat_uuid))
        chat, bot = found
        adapter = self._channels.get(bot.channel)
        wait_s = adapter.live_wait_s(bot.options)
        if wait_s is None or not bot.usable:
            return _OFF
        row = await self._row(system, client_id, chat)
        if row.status in (LiveStatus.CLOSED, LiveStatus.FAILED):
            return _OFF
        live_uuid, status = row.live_uuid, row.status
        await self._session.commit()

        later = LiveState(True, wait_s * _SLOW_DOWN)
        credential = await self._vault.open(bot)
        if credential is None:
            return later
        key = str(live_uuid)
        if status == LiveStatus.NEW:
            result = await adapter.open_live(credential, bot.options, chat.target(), key)
            if result.outcome is SendOutcome.REJECTED:
                await self._move(live_uuid, LiveStatus.FAILED, result.reason)
                return _OFF
            if result.outcome is not SendOutcome.SENT:
                return later
            if not await self._move(live_uuid, LiveStatus.OPEN):
                return _OFF
        if not text.strip():
            return LiveState(True, wait_s)
        shown = split_text(text, adapter.spec.text_limit())[0]
        result = await adapter.write_live(credential, key, shown)
        if result.outcome is SendOutcome.REJECTED:
            await self._move(live_uuid, LiveStatus.FAILED, result.reason)
            await adapter.fail_live(credential, key)
            return _OFF
        return LiveState(True, wait_s) if result.outcome is SendOutcome.SENT else later

    async def _row(self, system: str, client_id: str, chat: Chat) -> Live:
        same = select(Live).where(Live.system == system, Live.client_id == client_id)
        row = await self._session.scalar(same)
        if row is not None:
            return row
        row = Live(
            system=system,
            client_id=client_id,
            bot_uuid=chat.bot_uuid,
            chat_uuid=chat.chat_uuid,
            status=LiveStatus.NEW.value,
        )
        try:
            async with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError:
            return (await self._session.scalars(same)).one()
        return row

    async def _move(self, live_uuid: UUID, status: LiveStatus, error: str | None = None) -> bool:
        row = await self._session.scalar(
            select(Live)
            .where(Live.live_uuid == live_uuid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        moved = row is not None and row.status in (LiveStatus.NEW, LiveStatus.OPEN)
        if row is not None and moved:
            row.status, row.problem = status.value, error
        await self._session.commit()
        return moved
