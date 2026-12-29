from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import SOURCE_LOCALE, dump_text, load_text, localize, utcnow, uuid7
from atlas_notices import Notices
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Contact
from ..bots import Bot, BotService, CredentialVault
from ..channels import (
    Button,
    ChannelRegistry,
    Content,
    Credential,
    SendOutcome,
    SendResult,
)
from ..db.queue import BACKOFF_S, retry_at
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..inbound.model import Chat
from ..notices import WORK_READY
from .finding import Found, PeopleFinder
from .fitting import split_text
from .model import Live, LiveStatus, Outbound, Recipient, Send, SendStatus

__all__ = ["OWN", "Notice", "NoticeResult", "OutboundService", "Outgoing", "PersonResult", "Result"]

logger = logging.getLogger(__name__)

OWN = "message"
TEST = t("test.body")
SYSTEM_BUSY_TEXT = t("reply.busy")
_LIVE_TRIES = 3

type Languages = Callable[[Collection[str]], Awaitable[dict[str, str]]]


@dataclass(frozen=True)
class Outgoing:
    client_id: str | None
    chat_uuid: UUID
    title: str
    text: str
    button: Button | None = None
    live: str | None = None


@dataclass(frozen=True)
class Notice:
    client_id: str | None
    bot_uuid: UUID
    uids: Sequence[str]
    title: str
    text: str
    button: Button | None = None


@dataclass(frozen=True)
class _Piece:
    part: int
    body: str
    button: dict[str, str] | None


@dataclass(frozen=True)
class PersonResult:
    uid: str
    status: SendStatus
    reason: str | None


@dataclass(frozen=True)
class NoticeResult:
    client_id: str
    status: SendStatus
    reason: str | None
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
        languages: Languages,
    ) -> None:
        self._session = session
        self._channels = channels
        self._bots = bots
        self._vault = vault
        self._notices = notices
        self._finder = finder
        self._languages = languages

    async def submit(self, system: str, messages: Sequence[Outgoing]) -> None:
        chats = await self._chats(system, {m.chat_uuid for m in messages})
        for m in messages:
            if m.chat_uuid not in chats:
                raise NotFound("CHAT_NOT_FOUND", t("chat.missing"), chat_id=str(m.chat_uuid))
        known = await self._known(system, [m.client_id for m in messages])
        lives = await self._lives(system, {m.live for m in messages if m.live})
        # 逐个：两个请求同时交同一个编号时靠唯一约束分先后，撞上的那条单独退回；一批最多 100 条
        for m in messages:
            if m.client_id in known:
                continue
            known.add(m.client_id)
            try:
                async with self._session.begin_nested():
                    self._add(system, m, *chats[m.chat_uuid], lives.get(m.live or ""))
            except IntegrityError:
                continue
        self._notices.after_commit(self._session, WORK_READY)

    async def _lives(self, system: str, client_ids: Collection[str]) -> dict[str, Live]:
        if not client_ids:
            return {}
        rows = await self._session.scalars(
            select(Live)
            .where(Live.system == system, Live.client_id.in_(list(client_ids)))
            .with_for_update()
        )
        return {row.client_id: row for row in rows}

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
                raise NotFound("BOT_NOT_FOUND", t("bot.missing"), bot_id=str(n.bot_uuid))
            if self._to_group(bots[n.bot_uuid]) == bool(n.uids):
                raise Invalid(
                    "NOTICE_TARGET_WRONG",
                    t("notice.groupNoPeople") if n.uids else t("notice.choosePeople"),
                    bot_id=str(n.bot_uuid),
                )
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

    def _to_group(self, bot: Bot) -> bool:
        return self._channels.get(bot.channel).spec.kind == "group"

    async def test(self, bot: Bot, uid: str) -> UUID:
        if not bot.usable:
            raise Conflict("BOT_NOT_READY", bot.problem or t("bot.disabled"))
        to = [] if self._to_group(bot) else [uid]
        message = self._add_notice(
            OWN, bot, Notice(None, bot.bot_uuid, to, localize(t("test.title")), localize(TEST))
        )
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
            raise Conflict("NOTHING_TO_RESEND", t("send.nothingToResend"))
        if any(s.body is None for s in sends):
            raise Conflict("CONTENT_CLEARED", t("send.contentCleared"))
        if lost:
            await self._again(sends, lost)
        kept = set(
            await self._session.scalars(
                select(Recipient.batch).where(Recipient.message_uuid == message_uuid)
            )
        )
        empty = [s.id for s in stuck if kept and s.batch is not None and s.batch not in kept]
        now = utcnow()
        for s in stuck:
            if s.id not in empty:
                s.status, s.problem, s.attempts = SendStatus.QUEUED.value, None, 0
                s.next_try_at = now
        if empty:
            await self._session.flush()
            await self._session.execute(delete(Send).where(Send.id.in_(empty)))
        self._notices.after_commit(self._session, WORK_READY)

    async def _again(self, sends: list[Send], lost: list[Recipient]) -> None:
        first = sends[0]
        batch = max(s.batch or 0 for s in sends) + 1
        for p in lost:
            p.batch, p.problem, p.external_id = batch, None, None
        pieces = [_piece(s) for s in sends if s.batch == first.batch]
        self._session.add_all(_sends(first.message_uuid, first.bot_uuid, batch, pieces))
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
            raise Conflict("NOTHING_TO_SETTLE", t("send.settled"))
        for s in unknown:
            s.status, s.problem = SendStatus.SENT.value, None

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
        pieces = _cut(n.text, spec.text_limit(), n.button)
        if not n.uids:
            self._session.add_all(_sends(message, bot.bot_uuid, 0, pieces))
            return message
        uids = list(dict.fromkeys(n.uids))
        for batch, start in enumerate(range(0, len(uids), spec.notify_batch)):
            self._session.add_all(
                Recipient(message_uuid=message, uid=uid, batch=batch)
                for uid in uids[start : start + spec.notify_batch]
            )
            self._session.add_all(_sends(message, bot.bot_uuid, batch, pieces))
        return message

    async def notice(self, chat_uuid: UUID, text: str) -> None:
        chat = await self._session.scalar(select(Chat).where(Chat.chat_uuid == chat_uuid))
        if chat is None:
            return
        bot = await self._session.scalar(select(Bot).where(Bot.bot_uuid == chat.bot_uuid))
        if bot is None:
            return
        contact = await self._session.scalar(
            select(Contact.uid).where(
                Contact.channel == bot.channel,
                Contact.external_id == chat.peer_id,
                Contact.uid.is_not(None),
            )
        )
        spoken = await self._languages([u for u in (contact, bot.created_by) if u])
        locale = spoken.get(contact or "") or spoken.get(bot.created_by) or SOURCE_LOCALE
        said = Outgoing(None, chat_uuid, localize(t("reply.title"), locale), localize(text, locale))
        self._add(OWN, said, chat, bot)
        self._notices.after_commit(self._session, WORK_READY)

    def _add(
        self, system: str, m: Outgoing, chat: Chat, bot: Bot, live: Live | None = None
    ) -> None:
        message = uuid7()
        if live is not None and live.chat_uuid != chat.chat_uuid:
            live = None
        if live is not None:
            _close(live)
        self._session.add(
            Outbound(
                message_uuid=message,
                system=system,
                client_id=m.client_id,
                bot_uuid=bot.bot_uuid,
                chat_uuid=chat.chat_uuid,
                title=m.title,
                live_uuid=live.live_uuid if live is not None else None,
            )
        )
        limit = self._channels.get(bot.channel).spec.text_limit()
        self._session.add_all(
            Send(
                message_uuid=message,
                bot_uuid=bot.bot_uuid,
                chat_uuid=chat.chat_uuid,
                order_key=str(chat.chat_uuid),
                part=p.part,
                body=p.body,
                button=p.button,
                status=SendStatus.QUEUED.value,
            )
            for p in _cut(m.text, limit, m.button)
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
            select(Outbound.client_id, Send.status, Send.error, Send.error_text)
            .join(Send, Send.message_uuid == Outbound.message_uuid)
            .where(
                Outbound.system == system,
                Outbound.client_id.in_(list(client_ids)),
                Outbound.chat_uuid.is_not(None),
            )
        )
        worst: dict[str, Result] = {}
        for client_id, status, error, error_text in rows:
            found = Result(client_id, SendStatus(status), load_text(error_text, error))
            held = worst.get(client_id)
            if held is None or _BADNESS[found.status] > _BADNESS[held.status]:
                worst[client_id] = found
        return list(worst.values())

    async def notice_results(self, system: str, client_ids: Collection[str]) -> list[NoticeResult]:
        known = {
            message: client_id
            for message, client_id in await self._session.execute(
                select(Outbound.message_uuid, Outbound.client_id).where(
                    Outbound.system == system,
                    Outbound.client_id.in_(list(client_ids)),
                    Outbound.chat_uuid.is_(None),
                )
            )
        }
        if not known:
            return []
        people = await self._session.scalars(
            select(Recipient).where(Recipient.message_uuid.in_(known)).order_by(Recipient.id)
        )
        sends = await self._session.scalars(select(Send).where(Send.message_uuid.in_(known)))
        worst: dict[tuple[UUID, int | None], Send] = {}
        overall: dict[UUID, Send] = {}
        for send in sends:
            key = (send.message_uuid, send.batch)
            worst[key] = _worse(worst.get(key), send)
            overall[send.message_uuid] = _worse(overall.get(send.message_uuid), send)
        found = {
            message: NoticeResult(known[message], SendStatus(send.status), send.problem, [])
            for message, send in overall.items()
        }
        for person in people:
            send = worst[(person.message_uuid, person.batch)]
            found[person.message_uuid].people.append(
                PersonResult(
                    person.uid,
                    SendStatus.FAILED if person.problem is not None else SendStatus(send.status),
                    person.problem or send.problem,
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
        message = await self._session.scalar(
            select(Outbound).where(Outbound.message_uuid == send.message_uuid)
        )
        button = _button(send)
        content = Content(
            message.title if message is not None else "",
            send.body or "",
            button,
            headed=button is not None and send.part == 0,
        )
        live = None
        if send.part == 0 and message is not None and message.live_uuid is not None:
            live = await self._session.scalar(
                select(Live.live_uuid).where(
                    Live.live_uuid == message.live_uuid, Live.status == LiveStatus.CLOSED.value
                )
            )
        attempts = send.attempts
        sealed = bot.credential_kms if bot is not None else ""
        await self._session.commit()

        result = await self._send(bot, chat, content, live, attempts)

        await self._finish(send_uuid, result, bot, sealed)

    async def _finish(
        self, send_uuid: UUID, result: SendResult, bot: Bot | None, sealed: str
    ) -> None:
        send = await self._get(send_uuid)
        if send is None or send.status != SendStatus.SENDING:
            return
        self._settle(send, result)
        if result.credential_bad and bot is not None:
            await self._bots.mark_invalid(
                bot.bot_uuid, sealed, result.reason or t("bot.badCredential")
            )
        self._notices.after_commit(self._session, WORK_READY)

    async def _send(
        self,
        bot: Bot | None,
        chat: Chat | None,
        content: Content,
        live: UUID | None,
        attempts: int,
    ) -> SendResult:
        if chat is None:
            return SendResult(SendOutcome.REJECTED, reason=t("bot.deleted"))
        opened = await self._open(bot)
        if isinstance(opened, SendResult):
            return opened
        usable, credential = opened
        adapter = self._channels.get(usable.channel)
        if live is not None:
            result = await adapter.close_live(credential, str(live), content)
            if result.outcome is SendOutcome.SENT or result.credential_bad:
                return result
            if result.outcome is not SendOutcome.REJECTED and attempts < _LIVE_TRIES:
                return SendResult(SendOutcome.RETRY, reason=result.reason)
            await self._session.execute(
                update(Live)
                .where(Live.live_uuid == live)
                .values(
                    status=LiveStatus.FAILED.value,
                    error=result.reason,
                    error_text=dump_text(result.reason),
                )
            )
            await self._session.commit()
            await adapter.fail_live(credential, str(live))
        return await adapter.send(credential, chat.target(), content)

    async def _open(self, bot: Bot | None) -> tuple[Bot, Credential] | SendResult:
        if bot is None:
            return SendResult(SendOutcome.REJECTED, reason=t("bot.deleted"))
        if not bot.usable:
            return SendResult(SendOutcome.REJECTED, reason=bot.problem or t("bot.disabled"))
        credential = await self._vault.open(bot)
        if credential is None:
            return SendResult(SendOutcome.RETRY, reason=t("send.kmsUnavailable"))
        return bot, credential

    async def _deliver_notice(self, send: Send) -> None:
        send_uuid, message, text = send.send_uuid, send.message_uuid, send.body or ""
        button, headed = _button(send), send.part == 0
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
        content = Content(title or "", text, button, headed)
        if self._to_group(usable):
            result = await adapter.notify(credential, [], content)
            await self._finish(send_uuid, result, bot, sealed)
            return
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
            result = SendResult(SendOutcome.REJECTED, reason=t("send.nobody"))
            await self._finish(send_uuid, result, bot, sealed)
            return
        peers = {p.external_id: p for p in people if p.external_id is not None}
        result = await adapter.notify(credential, list(peers), content)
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
                p.problem = found.missing[p.uid].reason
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
        rows = _sends(send.message_uuid, send.bot_uuid, batch, [_piece(s) for s in parts])
        for row in rows:
            row.attempts, row.next_try_at = send.attempts, retry_at(send.attempts)
            self._session.add(row)

    @staticmethod
    def _settle(send: Send, result: SendResult) -> None:
        send.problem = result.reason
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
            logger.warning("没发出去：%s %s：%s", send.send_uuid, send.status, send.problem)

    async def _get(self, send_uuid: UUID) -> Send | None:
        return await self._session.scalar(
            select(Send)
            .where(Send.send_uuid == send_uuid)
            .execution_options(populate_existing=True)
        )


def _close(live: Live) -> None:
    match live.status:
        case LiveStatus.OPEN:
            live.status = LiveStatus.CLOSED.value
        case LiveStatus.NEW:
            live.status, live.problem = LiveStatus.FAILED.value, t("send.cardNotCreated")


def _cut(text: str, limit: int, button: Button | None) -> list[_Piece]:
    texts = split_text(text, limit)
    last = {"text": button.text, "url": button.url} if button is not None else None
    return [_Piece(n, body, last if n == len(texts) - 1 else None) for n, body in enumerate(texts)]


def _piece(send: Send) -> _Piece:
    return _Piece(send.part, send.body or "", send.button)


def _button(send: Send) -> Button | None:
    return Button(**send.button) if send.button is not None else None


def _sends(message: UUID, bot_uuid: UUID, batch: int, pieces: Iterable[_Piece]) -> list[Send]:
    return [
        Send(
            message_uuid=message,
            bot_uuid=bot_uuid,
            batch=batch,
            order_key=f"{message}:{batch}",
            part=p.part,
            body=p.body,
            button=p.button,
            status=SendStatus.QUEUED.value,
        )
        for p in pieces
    ]


def _worse(held: Send | None, send: Send) -> Send:
    if held is None or _BADNESS[SendStatus(send.status)] > _BADNESS[SendStatus(held.status)]:
        return send
    return held


_BADNESS = {
    SendStatus.SENT: 0,
    SendStatus.QUEUED: 1,
    SendStatus.SENDING: 2,
    SendStatus.UNKNOWN: 3,
    SendStatus.FAILED: 4,
}
