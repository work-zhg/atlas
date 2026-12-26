from __future__ import annotations

from datetime import timedelta
from typing import Protocol
from uuid import UUID

from atlas_base import iso, utcnow
from atlas_notices import Notices
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import SystemRegistry
from ..accounts import AccountService, Contact, Verified
from ..bots import Bot
from ..channels import ChannelRegistry, InboundContent, RawMessage
from ..db.queue import retry_at
from ..delivery import DeliveryService
from ..notices import WORK_READY
from ..settings import MessageSettings
from .model import Chat, Inbound, InboundStatus

__all__ = ["InboundService", "Replier"]

REMIND_EVERY = timedelta(minutes=10)
MAX_ATTEMPTS = 5

EXTERNAL_PERSON = "这个机器人只给企业内部的员工使用。"
VERIFY_IN_PRIVATE = "你还没有验证身份。请先单独给我发一条消息，按提示完成验证，再到群里 @ 我。"
VERIFIED = "验证通过，以后可以直接和我对话。"
CODE_WRONG = "验证码不对或已经过期，请回到网页上重新获取。"
NOTIFY_ONLY = "这个机器人只发通知，不能对话。"
CODE_BLOCKED = "输错的次数太多，请过 10 分钟再试。"


class Replier(Protocol):
    async def notice(self, chat_uuid: UUID, text: str) -> None: ...


class InboundService:
    def __init__(
        self,
        session: AsyncSession,
        channels: ChannelRegistry,
        accounts: AccountService,
        delivery: DeliveryService,
        replier: Replier,
        notices: Notices,
        settings: MessageSettings,
        systems: SystemRegistry,
    ) -> None:
        self._session = session
        self._channels = channels
        self._accounts = accounts
        self._delivery = delivery
        self._replier = replier
        self._notices = notices
        self._settings = settings
        self._systems = systems

    async def accept(self, bot_uuid: UUID, raw: RawMessage) -> bool:
        row = Inbound(
            bot_uuid=bot_uuid,
            external_id=raw.message_id,
            conversation=raw.conversation,
            order_key=f"{bot_uuid}:{raw.conversation}",
            raw=raw.body,
            sent_at=raw.sent_at,
            status=InboundStatus.RECEIVED.value,
        )
        try:
            async with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError:
            return False
        self._notices.after_commit(self._session, WORK_READY)
        return True

    async def process(self, inbound_uuid: UUID) -> None:
        m = await self._session.scalar(
            select(Inbound).where(Inbound.inbound_uuid == inbound_uuid).with_for_update()
        )
        if m is None or m.status != InboundStatus.RECEIVED:
            return
        bot = await self._session.scalar(select(Bot).where(Bot.bot_uuid == m.bot_uuid))
        if bot is None:
            _ignore(m, "机器人已经删除")
            return
        bot.last_in_at = m.sent_at
        content = self._content(bot, m)
        chat = await self._chat(bot, m, content)
        m.chat_uuid = chat.chat_uuid
        self._notices.after_commit(self._session, WORK_READY)
        if content.sender is None:
            _ignore(m, "发送人不是企业内部的员工")
            if chat.kind == "group":
                await self._replier.notice(chat.chat_uuid, EXTERNAL_PERSON)
            return
        contact = await self._accounts.who(
            bot.channel, content.sender_org, content.sender, content.sender_name
        )
        m.account_uuid = contact.account_uuid
        coded = chat.kind == "single" and self._accounts.looks_like_code(content.text)
        if contact.uid is None and coded:
            await self._verify(bot, m, chat, contact, content.text)
        elif not self._systems.receives(bot.owner_system):
            _ignore(m, "所属系统只发通知，不接收消息")
            await self._replier.notice(chat.chat_uuid, NOTIFY_ONLY)
        elif contact.uid is not None:
            self._hand(bot, m, chat, content, contact.uid)
        else:
            await self._hold(m, chat)

    async def postpone(self, inbound_uuid: UUID, reason: str) -> None:
        m = await self._session.scalar(select(Inbound).where(Inbound.inbound_uuid == inbound_uuid))
        if m is None or m.status != InboundStatus.RECEIVED:
            return
        m.error = reason
        if m.attempts >= MAX_ATTEMPTS:
            m.status = InboundStatus.IGNORED.value
        else:
            m.next_try_at = retry_at(m.attempts)

    async def _hold(self, m: Inbound, chat: Chat) -> None:
        reminded = await self._session.scalar(
            select(Inbound.id)
            .where(
                Inbound.chat_uuid == chat.chat_uuid,
                Inbound.status == InboundStatus.UNVERIFIED.value,
                Inbound.created_at > utcnow() - REMIND_EVERY,
            )
            .limit(1)
        )
        m.status = InboundStatus.UNVERIFIED.value
        if reminded is not None:
            return
        await self._replier.notice(
            chat.chat_uuid,
            f"首次使用需要验证身份：\n\n"
            f"1. 打开 [我的渠道账号]({self._settings.accounts_url})，获取 6 位验证码\n"
            f"2. 把验证码发给我\n\n"
            f"验证通过后，刚才的消息会自动处理。"
            if chat.kind == "single"
            else VERIFY_IN_PRIVATE,
        )

    async def _verify(self, bot: Bot, m: Inbound, chat: Chat, contact: Contact, code: str) -> None:
        _ignore(m, "用于身份验证，不投递")
        m.raw = None
        result = await self._accounts.verify(contact, code)
        words = {
            Verified.OK: VERIFIED,
            Verified.WRONG: CODE_WRONG,
            Verified.BLOCKED: CODE_BLOCKED,
        }
        await self._replier.notice(chat.chat_uuid, words[result])
        if result is Verified.OK:
            await self._release(contact)

    async def _release(self, contact: Contact) -> None:
        held = await self._session.scalars(
            select(Inbound).where(
                Inbound.account_uuid == contact.account_uuid,
                Inbound.status == InboundStatus.UNVERIFIED.value,
            )
        )
        now = utcnow()
        for m in held:
            m.status, m.next_try_at, m.attempts = InboundStatus.RECEIVED.value, now, 0

    def _hand(self, bot: Bot, m: Inbound, chat: Chat, content: InboundContent, uid: str) -> None:
        m.status = InboundStatus.HANDED.value
        self._delivery.put(
            bot.owner_system,
            "message",
            f"chat:{chat.chat_uuid}",
            {
                "bot_id": str(bot.bot_uuid),
                "chat_id": str(chat.chat_uuid),
                "chat_kind": chat.kind,
                "chat_title": chat.title,
                "from": {"uid": uid, "name": content.sender_name},
                "text": content.text,
                "skipped": list(content.skipped),
                "sent_at": iso(m.sent_at),
            },
            inbound_uuid=m.inbound_uuid,
            chat_uuid=chat.chat_uuid,
            uid=uid,
        )

    def _content(self, bot: Bot, m: Inbound) -> InboundContent:
        raw = RawMessage(m.external_id, m.conversation, m.sent_at, m.raw or {})
        return self._channels.get(bot.channel).normalize(raw)

    async def _chat(self, bot: Bot, m: Inbound, content: InboundContent) -> Chat:
        chat = await self._session.scalar(
            select(Chat).where(Chat.bot_uuid == bot.bot_uuid, Chat.external_id == m.conversation)
        )
        if chat is None:
            chat = Chat(bot_uuid=bot.bot_uuid, external_id=m.conversation, kind=content.chat_kind)
            self._session.add(chat)
        if content.chat_kind == "single":
            chat.peer_id = content.sender
        chat.title = content.chat_title or chat.title
        chat.last_in_at = m.sent_at
        await self._session.flush()
        return chat


def _ignore(m: Inbound, reason: str) -> None:
    m.status, m.error = InboundStatus.IGNORED.value, reason
