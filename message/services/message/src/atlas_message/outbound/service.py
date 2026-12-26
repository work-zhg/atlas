from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_notices import Notices
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..bots import Bot, BotService, CredentialVault
from ..channels import ChannelRegistry, Credential, SendOutcome, SendResult
from ..db.queue import BACKOFF_S, retry_at
from ..errors import Conflict, NotFound
from ..inbound.model import Chat
from ..notices import WORK_READY
from .finding import Found, PeopleFinder
from .fitting import split_text
from .model import Outbound, Recipient, Send, SendStatus

__all__ = ["OWN", "Notice", "NoticeResult", "OutboundService", "Outgoing", "PersonResult", "Result"]

logger = logging.getLogger(__name__)

OWN = "message"
TEST = "收到这条消息，说明机器人可以正常发送通知。"
SYSTEM_BUSY_TEXT = "系统忙，稍后回复你。"


@dataclass(frozen=True)
class Outgoing:
    client_id: str
    chat_uuid: UUID
    title: str
    text: str


@dataclass(frozen=True)
class Notice:
    client_id: str | None
    bot_uuid: UUID
    uids: Sequence[str]
    title: str
    text: str


@dataclass(frozen=True)
class PersonResult:
    uid: str
    status: SendStatus
    reason: str | None


@dataclass(frozen=True)
class NoticeResult:
    client_id: str
    people: list[PersonResult]


@dataclass(frozen=True)
class Result:
    client_id: str
    status: SendStatus
    reason: str | None


class OutboundService:
    def __init__(
        self,
        session: AsyncSession,
        channels: ChannelRegistry,
        bots: BotService,
        vault: CredentialVault,
        notices: Notices,
        finder: PeopleFinder,
    ) -> None:
        self._session = session
        self._channels = channels
        self._bots = bots
        self._vault = vault
        self._notices = notices
        self._finder = finder

    async def submit(self, system: str, messages: Sequence[Outgoing]) -> None:
        chats = await self._chats(system, {m.chat_uuid for m in messages})
        for m in messages:
            if m.chat_uuid not in chats:
                raise NotFound("CHAT_NOT_FOUND", "没有这个会话", chat_id=str(m.chat_uuid))
        known = await self._known(system, [m.client_id for m in messages])
        # 逐个：两个请求同时交同一个编号时靠唯一约束分先后，撞上的那条单独退回；一批最多 100 条
        for m in messages:
            if m.client_id in known:
                continue
            known.add(m.client_id)
            try:
                async with self._session.begin_nested():
                    self._add(system, m.client_id, *chats[m.chat_uuid], m.title, m.text)
            except IntegrityError:
                continue
        self._notices.after_commit(self._session, WORK_READY)

    async def _known(self, system: str, client_ids: Collection[str | None]) -> set[str | None]:
        return set(
            await self._session.scalars(
                select(Outbound.client_id).where(
                    Outbound.system == system, Outbound.client_id.in_(list(client_ids))
                )
            )
        )

    async def submit_notices(self, system: str, notices: Sequence[Notice]) -> None:
        bots = {b.bot_uuid: b for b in await self._bots.many(system, {n.bot_uuid for n in notices})}
        for n in notices:
            if n.bot_uuid not in bots:
                raise NotFound("BOT_NOT_FOUND", "没有这个机器人", bot_id=str(n.bot_uuid))
        known = await self._known(system, [n.client_id for n in notices])
        # 逐个：两个请求同时交同一个编号时靠唯一约束分先后，撞上的那条单独退回；一批最多 20 条
        for n in notices:
            if n.client_id in known:
                continue
            known.add(n.client_id)
            try:
                async with self._session.begin_nested():
                    self._add_notice(system, bots[n.bot_uuid], n)
            except IntegrityError:
                continue
        self._notices.after_commit(self._session, WORK_READY)

    async def test(self, bot: Bot, uid: str) -> UUID:
        if not bot.usable:
            raise Conflict("BOT_NOT_READY", bot.reason or "机器人已停用")
        message = self._add_notice(OWN, bot, Notice(None, bot.bot_uuid, [uid], "测试消息", TEST))
        await self._session.flush()
        self._notices.after_commit(self._session, WORK_READY)
        return message

    async def last_of(self, bot_uuid: UUID) -> Send | None:
        return await self._session.scalar(
            select(Send)
            .where(
                Send.bot_uuid == bot_uuid,
                Send.status.not_in([SendStatus.QUEUED.value, SendStatus.SENDING.value]),
            )
            .order_by(Send.id.desc())
            .limit(1)
        )

    async def resend(self, message_uuid: UUID) -> None:
        sends = list(
            await self._session.scalars(
                select(Send)
                .where(Send.message_uuid == message_uuid)
                .order_by(Send.id)
                .with_for_update()
            )
        )
        lost = list(
            await self._session.scalars(
                select(Recipient).where(
                    Recipient.message_uuid == message_uuid, Recipient.error.is_not(None)
                )
            )
        )
        stuck = [s for s in sends if s.status in (SendStatus.FAILED, SendStatus.UNKNOWN)]
        if any(s.status in (SendStatus.QUEUED, SendStatus.SENDING) for s in sends) or not (
            stuck or lost
        ):
            raise Conflict("NOTHING_TO_RESEND", "这条消息没有要重发的")
        if any(s.body is None for s in sends):
            raise Conflict("CONTENT_CLEARED", "消息内容已过保留期，不能重发")
        if lost:
            await self._again(sends, lost)
        kept = set(
            await self._session.scalars(
                select(Recipient.batch).where(Recipient.message_uuid == message_uuid)
            )
        )
        empty = [s.id for s in stuck if s.batch is not None and s.batch not in kept]
        now = utcnow()
        for s in stuck:
            if s.id not in empty:
                s.status, s.error, s.attempts = SendStatus.QUEUED.value, None, 0
                s.next_try_at = now
        if empty:
            await self._session.flush()
            await self._session.execute(delete(Send).where(Send.id.in_(empty)))
        self._notices.after_commit(self._session, WORK_READY)

    async def _again(self, sends: list[Send], lost: list[Recipient]) -> None:
        first = sends[0]
        batch = max(s.batch or 0 for s in sends) + 1
        for p in lost:
            p.batch, p.error, p.external_id = batch, None, None
        texts = [(s.part, s.body or "") for s in sends if s.batch == first.batch]
        self._session.add_all(_pieces(first.message_uuid, first.bot_uuid, batch, texts))
        await self._session.flush()

    async def settle_unknown(self, message_uuid: UUID) -> None:
        unknown = list(
            await self._session.scalars(
                select(Send).where(
                    Send.message_uuid == message_uuid, Send.status == SendStatus.UNKNOWN.value
                )
            )
        )
        if not unknown:
            raise Conflict("NOTHING_TO_SETTLE", "这条消息的结果已经明确")
        for s in unknown:
            s.status, s.error = SendStatus.SENT.value, None

    def _add_notice(self, system: str, bot: Bot, n: Notice) -> UUID:
        message = uuid7()
        self._session.add(
            Outbound(
                message_uuid=message,
                system=system,
                client_id=n.client_id,
                bot_uuid=bot.bot_uuid,
                title=n.title,
            )
        )
        spec = self._channels.get(bot.channel).spec
        pieces = list(enumerate(split_text(n.text, spec.text_limit())))
        uids = list(dict.fromkeys(n.uids))
        for batch, start in enumerate(range(0, len(uids), spec.notify_batch)):
            self._session.add_all(
                Recipient(message_uuid=message, uid=uid, batch=batch)
                for uid in uids[start : start + spec.notify_batch]
            )
            self._session.add_all(_pieces(message, bot.bot_uuid, batch, pieces))
        return message

    async def notice(self, chat_uuid: UUID, text: str) -> None:
        chat = await self._session.scalar(select(Chat).where(Chat.chat_uuid == chat_uuid))
        if chat is None:
            return
        bot = await self._session.scalar(select(Bot).where(Bot.bot_uuid == chat.bot_uuid))
        if bot is None:
            return
        self._add(OWN, None, chat, bot, "提示", text)
        self._notices.after_commit(self._session, WORK_READY)

    def _add(
        self, system: str, client_id: str | None, chat: Chat, bot: Bot, title: str, text: str
    ) -> None:
        message = uuid7()
        self._session.add(
            Outbound(
                message_uuid=message,
                system=system,
                client_id=client_id,
                bot_uuid=bot.bot_uuid,
                chat_uuid=chat.chat_uuid,
                title=title,
            )
        )
        limit = self._channels.get(bot.channel).spec.text_limit()
        self._session.add_all(
            Send(
                message_uuid=message,
                bot_uuid=bot.bot_uuid,
                chat_uuid=chat.chat_uuid,
                order_key=str(chat.chat_uuid),
                part=n,
                body=piece,
                status=SendStatus.QUEUED.value,
            )
            for n, piece in enumerate(split_text(text, limit))
        )

    async def _chats(
        self, system: str, chat_uuids: Collection[UUID]
    ) -> dict[UUID, tuple[Chat, Bot]]:
        rows = await self._session.execute(
            select(Chat, Bot)
            .join(Bot, Bot.bot_uuid == Chat.bot_uuid)
            .where(Chat.chat_uuid.in_(list(chat_uuids)), Bot.owner_system == system)
        )
        return {chat.chat_uuid: (chat, bot) for chat, bot in rows}

    async def results(self, system: str, client_ids: Collection[str]) -> list[Result]:
        rows = await self._session.execute(
            select(Outbound.client_id, Send.status, Send.error)
            .join(Send, Send.message_uuid == Outbound.message_uuid)
            .where(
                Outbound.system == system,
                Outbound.client_id.in_(list(client_ids)),
                Outbound.chat_uuid.is_not(None),
            )
        )
        worst: dict[str, Result] = {}
        for client_id, status, error in rows:
            found = Result(client_id, SendStatus(status), error)
            held = worst.get(client_id)
            if held is None or _BADNESS[found.status] > _BADNESS[held.status]:
                worst[client_id] = found
        return list(worst.values())

    async def notice_results(self, system: str, client_ids: Collection[str]) -> list[NoticeResult]:
        rows = await self._session.execute(
            select(Outbound.client_id, Recipient)
            .join(Recipient, Recipient.message_uuid == Outbound.message_uuid)
            .where(Outbound.system == system, Outbound.client_id.in_(list(client_ids)))
            .order_by(Recipient.id)
        )
        people = [(client_id, person) for client_id, person in rows]
        sends = await self._session.scalars(
            select(Send).where(Send.message_uuid.in_({p.message_uuid for _, p in people}))
        )
        worst: dict[tuple[UUID, int | None], Send] = {}
        for send in sends:
            key = (send.message_uuid, send.batch)
            held = worst.get(key)
            if held is None or _bad(send) > _bad(held):
                worst[key] = send
        found: dict[str, NoticeResult] = {}
        for client_id, person in people:
            send = worst[(person.message_uuid, person.batch)]
            failed = person.error is not None
            found.setdefault(client_id, NoticeResult(client_id, [])).people.append(
                PersonResult(
                    person.uid,
                    SendStatus.FAILED if failed else SendStatus(send.status),
                    person.error or send.error,
                )
            )
        return list(found.values())

    async def deliver(self, send_uuid: UUID) -> None:
        send = await self._get(send_uuid)
        if send is None or send.status != SendStatus.SENDING:
            return
        if send.batch is not None:
            await self._deliver_notice(send)
            return
        chat = await self._session.scalar(select(Chat).where(Chat.chat_uuid == send.chat_uuid))
        bot = await self._session.scalar(select(Bot).where(Bot.bot_uuid == send.bot_uuid))
        title = await self._session.scalar(
            select(Outbound.title).where(Outbound.message_uuid == send.message_uuid)
        )
        text = send.body or ""
        sealed = bot.credential_kms if bot is not None else ""
        await self._session.commit()

        result = await self._send(bot, chat, title or "", text)

        await self._finish(send_uuid, result, bot, sealed)

    async def _finish(
        self, send_uuid: UUID, result: SendResult, bot: Bot | None, sealed: str
    ) -> None:
        send = await self._get(send_uuid)
        if send is None or send.status != SendStatus.SENDING:
            return
        self._settle(send, result)
        if result.credential_bad and bot is not None:
            await self._bots.mark_invalid(bot.bot_uuid, sealed, result.reason or "渠道不认凭据")
        self._notices.after_commit(self._session, WORK_READY)

    async def _send(self, bot: Bot | None, chat: Chat | None, title: str, text: str) -> SendResult:
        if chat is None:
            return SendResult(SendOutcome.REJECTED, reason="机器人已经删除")
        opened = await self._open(bot)
        if isinstance(opened, SendResult):
            return opened
        usable, credential = opened
        return await self._channels.get(usable.channel).send(credential, chat.target(), title, text)

    async def _open(self, bot: Bot | None) -> tuple[Bot, Credential] | SendResult:
        if bot is None:
            return SendResult(SendOutcome.REJECTED, reason="机器人已经删除")
        if not bot.usable:
            return SendResult(SendOutcome.REJECTED, reason=bot.reason or "机器人停用了")
        credential = await self._vault.open(bot)
        if credential is None:
            return SendResult(SendOutcome.RETRY, reason="密钥管理服务暂时连不上")
        return bot, credential

    async def _deliver_notice(self, send: Send) -> None:
        send_uuid, message, text = send.send_uuid, send.message_uuid, send.body or ""
        bot = await self._session.scalar(select(Bot).where(Bot.bot_uuid == send.bot_uuid))
        title = await self._session.scalar(
            select(Outbound.title).where(Outbound.message_uuid == message)
        )
        people = list(
            await self._session.scalars(
                select(Recipient).where(
                    Recipient.message_uuid == message,
                    Recipient.batch == send.batch,
                    Recipient.error.is_(None),
                )
            )
        )
        sealed = bot.credential_kms if bot is not None else ""
        await self._session.commit()

        opened = await self._open(bot)
        if isinstance(opened, SendResult):
            await self._finish(send_uuid, opened, bot, sealed)
            return
        usable, credential = opened
        adapter = self._channels.get(usable.channel)
        unknown = [p.uid for p in people if p.external_id is None]
        if unknown:
            found = await self._finder.find(usable.bot_uuid, adapter, credential, unknown)
            people = await self._place(send, people, found)
            await self._session.commit()
            if found.later and not people:
                reason = next(iter(found.later.values()))
                result = SendResult(SendOutcome.RETRY, reason=reason)
                await self._finish(send_uuid, result, bot, sealed)
                return
        if not people:
            result = SendResult(SendOutcome.REJECTED, reason="没有能发到的人")
            await self._finish(send_uuid, result, bot, sealed)
            return
        peers = {p.external_id: p for p in people if p.external_id is not None}
        result = await adapter.notify(credential, list(peers), title or "", text)
        for peer, reason in result.missed.items():
            peers[peer].error = reason
        await self._finder.forget(usable.bot_uuid, [peers[p].uid for p in result.missed])
        await self._finish(send_uuid, result, bot, sealed)

    async def _place(self, send: Send, people: list[Recipient], found: Found) -> list[Recipient]:
        ready: list[Recipient] = []
        waiting: list[Recipient] = []
        for p in people:
            if p.external_id is None and p.uid in found.peers:
                p.external_id = found.peers[p.uid]
            if p.external_id is not None:
                ready.append(p)
            elif p.uid in found.missing:
                p.error = found.missing[p.uid].reason
            else:
                waiting.append(p)
        if ready and waiting:
            await self._set_aside(send, waiting)
        return ready

    async def _set_aside(self, send: Send, waiting: list[Recipient]) -> None:
        last = await self._session.scalar(
            select(func.max(Recipient.batch)).where(Recipient.message_uuid == send.message_uuid)
        )
        batch = int(last or 0) + 1
        for p in waiting:
            p.batch = batch
        parts = await self._session.scalars(
            select(Send).where(Send.message_uuid == send.message_uuid, Send.batch == send.batch)
        )
        rows = _pieces(
            send.message_uuid, send.bot_uuid, batch, [(s.part, s.body or "") for s in parts]
        )
        for row in rows:
            row.attempts, row.next_try_at = send.attempts, retry_at(send.attempts)
            self._session.add(row)

    @staticmethod
    def _settle(send: Send, result: SendResult) -> None:
        send.error = result.reason
        match result.outcome:
            case SendOutcome.SENT:
                send.status, send.sent_at = SendStatus.SENT.value, utcnow()
                send.external_id = result.external_id
            case SendOutcome.UNKNOWN:
                send.status = SendStatus.UNKNOWN.value
            case SendOutcome.RETRY if send.attempts <= len(BACKOFF_S):
                send.status, send.next_try_at = SendStatus.QUEUED.value, retry_at(send.attempts)
            case _:
                send.status = SendStatus.FAILED.value
        if send.status in (SendStatus.FAILED, SendStatus.UNKNOWN):
            logger.warning("没发出去：%s %s：%s", send.send_uuid, send.status, send.error)

    async def _get(self, send_uuid: UUID) -> Send | None:
        return await self._session.scalar(
            select(Send)
            .where(Send.send_uuid == send_uuid)
            .execution_options(populate_existing=True)
        )


def _pieces(
    message: UUID, bot_uuid: UUID, batch: int, pieces: Iterable[tuple[int, str]]
) -> list[Send]:
    return [
        Send(
            message_uuid=message,
            bot_uuid=bot_uuid,
            batch=batch,
            order_key=f"{message}:{batch}",
            part=n,
            body=piece,
            status=SendStatus.QUEUED.value,
        )
        for n, piece in pieces
    ]


def _bad(send: Send) -> int:
    return _BADNESS[SendStatus(send.status)]


_BADNESS = {
    SendStatus.SENT: 0,
    SendStatus.QUEUED: 1,
    SendStatus.SENDING: 2,
    SendStatus.UNKNOWN: 3,
    SendStatus.FAILED: 4,
}
