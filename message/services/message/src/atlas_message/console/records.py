from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import decode_cursor, encode_cursor
from sqlalchemy import ColumnElement, and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, SystemRegistry
from ..accounts import Contact
from ..bots import Bot
from ..channels import ChannelRegistry, RawMessage
from ..delivery import Delivery, DeliveryStatus
from ..errors import NotFound
from ..inbound import Chat, Inbound, InboundStatus
from ..outbound import OWN, Live, LiveStatus, Outbound, Recipient, Send, SendStatus

__all__ = [
    "Direction",
    "Filter",
    "PersonLine",
    "Record",
    "RecordDetail",
    "RecordService",
    "RecordStatus",
    "Step",
]

SEARCH_LIMIT = 200


class Direction(StrEnum):
    IN = "in"
    OUT = "out"


class RecordStatus(StrEnum):
    SENDING = "sending"
    SENT = "sent"
    PARTIAL = "partial"
    UNMATCHED = "unmatched"
    UNKNOWN = "unknown"
    FAILED = "failed"
    HANDLING = "handling"
    HANDED = "handed"
    STUCK = "stuck"
    HELD = "held"
    EXPIRED = "expired"
    IGNORED = "ignored"


OUTGOING = (
    RecordStatus.SENDING,
    RecordStatus.SENT,
    RecordStatus.PARTIAL,
    RecordStatus.UNMATCHED,
    RecordStatus.UNKNOWN,
    RecordStatus.FAILED,
)


@dataclass(frozen=True)
class Filter:
    direction: Direction | None = None
    status: RecordStatus | None = None
    system: str | None = None
    channel: str | None = None
    bot_uuid: UUID | None = None
    q: str = ""


@dataclass(frozen=True)
class Record:
    record_uuid: UUID
    direction: Direction
    at: datetime
    title: str
    private: bool
    who: str
    people: int
    bot_uuid: UUID
    bot_name: str | None
    channel_name: str | None
    system_name: str | None
    status: RecordStatus


@dataclass(frozen=True)
class PersonLine:
    name: str
    status: SendStatus
    reason: str | None


@dataclass(frozen=True)
class Step:
    text: str
    ok: bool = True
    at: datetime | None = None
    note: str | None = None


@dataclass(frozen=True)
class RecordDetail:
    record: Record
    steps: list[Step]
    people: list[PersonLine] = field(default_factory=list)
    text: str | None = None
    can_resend: bool = False


def _sends(*where: ColumnElement[bool]) -> ColumnElement[bool]:
    return (
        select(Send.id)
        .where(Send.message_uuid == Outbound.message_uuid, *where)
        .correlate(Outbound)
        .exists()
    )


def _recipients(*where: ColumnElement[bool]) -> ColumnElement[bool]:
    return (
        select(Recipient.id)
        .where(Recipient.message_uuid == Outbound.message_uuid, *where)
        .correlate(Outbound)
        .exists()
    )


_outgoing_status: ColumnElement[str] = case(
    (
        _sends(Send.status.in_([SendStatus.QUEUED.value, SendStatus.SENDING.value])),
        RecordStatus.SENDING.value,
    ),
    (
        and_(
            _recipients(),
            ~_recipients(or_(Recipient.external_id.is_not(None), Recipient.error.is_(None))),
        ),
        RecordStatus.UNMATCHED.value,
    ),
    (_sends(Send.status == SendStatus.UNKNOWN.value), RecordStatus.UNKNOWN.value),
    (
        and_(
            _sends(Send.status == SendStatus.SENT.value),
            or_(
                _sends(Send.status == SendStatus.FAILED.value),
                _recipients(Recipient.error.is_not(None)),
            ),
        ),
        RecordStatus.PARTIAL.value,
    ),
    (_sends(Send.status == SendStatus.FAILED.value), RecordStatus.FAILED.value),
    else_=RecordStatus.SENT.value,
)

_incoming_status: ColumnElement[str] = case(
    (Inbound.status == InboundStatus.RECEIVED.value, RecordStatus.HANDLING.value),
    (Inbound.status == InboundStatus.UNVERIFIED.value, RecordStatus.HELD.value),
    (Inbound.status == InboundStatus.EXPIRED.value, RecordStatus.EXPIRED.value),
    (Inbound.status == InboundStatus.IGNORED.value, RecordStatus.IGNORED.value),
    (Delivery.status == DeliveryStatus.FAILED.value, RecordStatus.STUCK.value),
    (
        and_(Delivery.status == DeliveryStatus.WAITING.value, Delivery.error.is_not(None)),
        RecordStatus.STUCK.value,
    ),
    (Delivery.status == DeliveryStatus.WAITING.value, RecordStatus.HANDLING.value),
    else_=RecordStatus.HANDED.value,
)


class RecordService:
    def __init__(
        self,
        session: AsyncSession,
        access: AccessControl,
        channels: ChannelRegistry,
        systems: SystemRegistry,
    ) -> None:
        self._session = session
        self._access = access
        self._channels = channels
        self._systems = systems

    async def page(
        self, f: Filter, *, cursor: str | None, size: int
    ) -> tuple[list[Record], str | None]:
        uids: list[str] = []
        if f.q.strip():
            staff, _ = await self._access.staff(f.q.strip(), page=1, size=SEARCH_LIMIT)
            uids = [u["id"] for u in staff]
        after = decode_cursor(cursor) if cursor else None
        found: list[Record] = []
        if self._covers(f, Direction.OUT):
            found += await self._outgoing(self._out_where(f, uids), after, size + 1)
        if self._covers(f, Direction.IN):
            found += await self._incoming(self._in_where(f, uids), after, size + 1)
        found.sort(key=lambda r: (r.at, r.record_uuid), reverse=True)
        page = found[:size]
        more = len(found) > size
        return page, encode_cursor(page[-1].at, page[-1].record_uuid) if more else None

    async def detail(self, direction: Direction, record_uuid: UUID) -> RecordDetail:
        if direction is Direction.OUT:
            rows = await self._outgoing([Outbound.message_uuid == record_uuid], None, 1)
            if rows:
                return await self._sent(rows[0])
        else:
            rows = await self._incoming([Inbound.inbound_uuid == record_uuid], None, 1)
            if rows:
                return await self._heard(rows[0])
        raise NotFound("RECORD_NOT_FOUND", "消息记录不存在")

    @staticmethod
    def _covers(f: Filter, direction: Direction) -> bool:
        if f.direction is not None and f.direction is not direction:
            return False
        return f.status is None or (f.status in OUTGOING) == (direction is Direction.OUT)

    @staticmethod
    def _common(f: Filter) -> list[ColumnElement[bool]]:
        where: list[ColumnElement[bool]] = []
        if f.system:
            where.append(Bot.owner_system == f.system)
        if f.channel:
            where.append(Bot.channel == f.channel)
        if f.bot_uuid:
            where.append(Bot.bot_uuid == f.bot_uuid)
        return where

    def _out_where(self, f: Filter, uids: list[str]) -> list[ColumnElement[bool]]:
        where = self._common(f)
        if f.status is not None:
            where.append(_outgoing_status == f.status.value)
        if q := f.q.strip():
            peers = select(Contact.external_id).where(_person_like(q, uids))
            where.append(
                or_(
                    Bot.name.icontains(q, autoescape=True),
                    and_(
                        Outbound.chat_uuid.is_(None), Outbound.title.icontains(q, autoescape=True)
                    ),
                    Chat.title.icontains(q, autoescape=True),
                    Chat.peer_id.in_(peers),
                    _recipients(Recipient.uid.in_(uids)),
                )
            )
        return where

    def _in_where(self, f: Filter, uids: list[str]) -> list[ColumnElement[bool]]:
        where = self._common(f)
        if f.status is not None:
            where.append(_incoming_status == f.status.value)
        if q := f.q.strip():
            where.append(or_(Bot.name.icontains(q, autoescape=True), _person_like(q, uids)))
        return where

    async def _outgoing(
        self,
        where: Sequence[ColumnElement[bool]],
        after: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[Record]:
        stmt = (
            select(Outbound, Bot, Chat, _outgoing_status)
            .outerjoin(Bot, Bot.bot_uuid == Outbound.bot_uuid)
            .outerjoin(Chat, Chat.chat_uuid == Outbound.chat_uuid)
            .where(*where, *_after(Outbound.created_at, Outbound.message_uuid, after))
            .order_by(Outbound.created_at.desc(), Outbound.message_uuid.desc())
            .limit(limit)
        )
        rows = [
            (m, bot, chat, status) for m, bot, chat, status in await self._session.execute(stmt)
        ]
        if not rows:
            return []
        notices = {m.message_uuid for m, _, chat, _ in rows if chat is None}
        counted: dict[UUID, tuple[int, str]] = {}
        if notices:
            for message, n, first in await self._session.execute(
                select(Recipient.message_uuid, func.count(), func.min(Recipient.uid))
                .where(Recipient.message_uuid.in_(notices))
                .group_by(Recipient.message_uuid)
            ):
                counted[message] = (int(n), first)
        lengths: dict[UUID, int] = {}
        replies = {m.message_uuid for m, _, chat, _ in rows if chat is not None}
        if replies:
            for message, n in await self._session.execute(
                select(Send.message_uuid, func.sum(func.length(Send.body)))
                .where(Send.message_uuid.in_(replies), Send.body.is_not(None))
                .group_by(Send.message_uuid)
            ):
                lengths[message] = int(n)
        peers = await self._peers({c.peer_id for _, _, c, _ in rows if c is not None and c.peer_id})
        names = await self._access.names(
            {first for _, first in counted.values()}
            | {p.uid for p in peers.values() if p.uid is not None}
        )
        out: list[Record] = []
        for m, bot, chat, status in rows:
            if chat is not None:
                contact = peers.get((bot.channel, chat.peer_id)) if bot and chat.peer_id else None
                who, people = chat.title or _called(contact, names), 1
                title = (
                    "系统提示"
                    if m.system == OWN
                    else _sized("文本回复", lengths.get(m.message_uuid))
                )
            else:
                people, first = counted.get(m.message_uuid, (0, ""))
                who = names.get(first, "未知员工") if people else "机器人所在的群"
                title = m.title
            out.append(
                Record(
                    m.message_uuid,
                    Direction.OUT,
                    m.created_at,
                    title,
                    chat is not None or m.chat_uuid is not None,
                    who,
                    people,
                    m.bot_uuid,
                    bot.name if bot else None,
                    self._channel(bot),
                    self._system(bot, m.system),
                    RecordStatus(status),
                )
            )
        return out

    async def _incoming(
        self,
        where: Sequence[ColumnElement[bool]],
        after: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[Record]:
        stmt = (
            select(Inbound, Bot, Contact, _incoming_status)
            .outerjoin(Bot, Bot.bot_uuid == Inbound.bot_uuid)
            .outerjoin(Contact, Contact.account_uuid == Inbound.account_uuid)
            .outerjoin(Delivery, Delivery.inbound_uuid == Inbound.inbound_uuid)
            .where(*where, *_after(Inbound.created_at, Inbound.inbound_uuid, after))
            .order_by(Inbound.created_at.desc(), Inbound.inbound_uuid.desc())
            .limit(limit)
        )
        rows = [(m, bot, who, status) for m, bot, who, status in await self._session.execute(stmt)]
        names = await self._access.names({c.uid for _, _, c, _ in rows if c is not None and c.uid})
        return [
            Record(
                m.inbound_uuid,
                Direction.IN,
                m.created_at,
                _sized("文本消息", self._length(m, bot)),
                True,
                _called(contact, names),
                1,
                m.bot_uuid,
                bot.name if bot else None,
                self._channel(bot),
                self._system(bot, None),
                RecordStatus(status),
            )
            for m, bot, contact, status in rows
        ]

    async def _sent(self, r: Record) -> RecordDetail:
        sends = list(
            await self._session.scalars(
                select(Send).where(Send.message_uuid == r.record_uuid).order_by(Send.id)
            )
        )
        people = list(
            await self._session.scalars(
                select(Recipient)
                .where(Recipient.message_uuid == r.record_uuid)
                .order_by(Recipient.id)
            )
        )
        steps = [Step(f"{r.system_name or '接入应用'} 提交发送请求", at=r.at), Step("已存储并去重")]
        placed = [p for p in people if p.external_id is not None]
        missing = [p for p in people if p.external_id is None and p.error is not None]
        if placed:
            steps.append(Step(f"已匹配 {len(placed)} 人的渠道账号"))
        if missing:
            steps.append(Step(f"{len(missing)} 人未匹配到渠道账号", ok=False))
        live = await self._session.scalar(
            select(Live)
            .join(Outbound, Outbound.live_uuid == Live.live_uuid)
            .where(Outbound.message_uuid == r.record_uuid)
        )
        if live is not None and live.status == LiveStatus.FAILED:
            steps.append(Step("流式输出失败，已改为普通消息", ok=False, note=live.error))
        elif live is not None:
            steps.append(Step("已流式输出"))
        steps += _outcomes(sends, unplaced=bool(people) and not placed)
        names = await self._access.names({p.uid for p in people})
        by_batch: dict[int | None, Send] = {}
        for s in sends:
            held = by_batch.get(s.batch)
            if held is None or _weight(s) > _weight(held):
                by_batch[s.batch] = s
        lines = [_line(p, names, by_batch.get(p.batch)) for p in people]
        whole = bool(sends) and all(s.body is not None for s in sends)
        first = sends[0].batch if sends else None
        text = (
            "\n".join(s.body or "" for s in sorted(sends, key=_part) if s.batch == first)
            if whole and not r.private
            else None
        )
        lost = r.status in (
            RecordStatus.PARTIAL,
            RecordStatus.UNMATCHED,
            RecordStatus.UNKNOWN,
            RecordStatus.FAILED,
        )
        return RecordDetail(r, steps, lines, text, can_resend=lost and whole)

    async def _heard(self, r: Record) -> RecordDetail:
        m = await self._session.scalar(select(Inbound).where(Inbound.inbound_uuid == r.record_uuid))
        d = await self._session.scalar(
            select(Delivery).where(Delivery.inbound_uuid == r.record_uuid)
        )
        if m is None:
            raise NotFound("RECORD_NOT_FOUND", "消息记录不存在")
        steps = [Step(f"接收自{r.channel_name or '渠道'}", at=m.sent_at), Step("已存储并去重")]
        system = r.system_name or "所属应用"
        match r.status:
            case RecordStatus.HELD:
                steps.append(
                    Step("发送人尚未验证身份", ok=False, note="已回复验证指引，验证通过后自动投递")
                )
            case RecordStatus.EXPIRED:
                steps.append(Step("发送人未在保留期内验证身份，消息已丢弃", ok=False))
            case RecordStatus.IGNORED:
                steps.append(Step("未投递", ok=False, note=m.error))
            case RecordStatus.HANDED:
                steps.append(Step(f"已识别用户：{r.who}"))
                steps.append(Step(f"已投递至 {system}", at=d.delivered_at if d else None))
            case RecordStatus.STUCK if d is not None:
                steps.append(Step(f"已识别用户：{r.who}"))
                waiting = d.status == DeliveryStatus.WAITING
                steps.append(
                    Step(
                        f"投递至 {system} 失败，已尝试 {d.attempts} 次",
                        ok=False,
                        note=f"{d.error}；{'将继续重试' if waiting else '已停止重试'}",
                    )
                )
            case _:
                steps.append(Step(f"等待投递至 {system}", note=m.error))
        return RecordDetail(r, steps)

    async def _peers(self, ids: Collection[str]) -> dict[tuple[str, str], Contact]:
        if not ids:
            return {}
        rows = await self._session.scalars(select(Contact).where(Contact.external_id.in_(ids)))
        return {(c.channel, c.external_id): c for c in rows}

    def _length(self, m: Inbound, bot: Bot | None) -> int | None:
        if m.raw is None or bot is None:
            return None
        raw = RawMessage(m.external_id, m.conversation, m.sent_at, m.raw)
        return len(self._channels.get(bot.channel).normalize(raw).text)

    def _channel(self, bot: Bot | None) -> str | None:
        return self._channels.get(bot.channel).spec.name if bot else None

    def _system(self, bot: Bot | None, system: str | None) -> str | None:
        code = bot.owner_system if bot else system
        return None if code is None or code == OWN else self._systems.name(code)


def _person_like(q: str, uids: list[str]) -> ColumnElement[bool]:
    return or_(Contact.display_name.icontains(q, autoescape=True), Contact.uid.in_(uids))


def _after(at: Any, key: Any, after: tuple[datetime, UUID] | None) -> list[ColumnElement[bool]]:
    if after is None:
        return []
    when, last = after
    return [or_(at < when, and_(at == when, key < last))]


def _called(contact: Contact | None, names: dict[str, str]) -> str:
    if contact is None:
        return "未知用户"
    return names.get(contact.uid or "") or contact.display_name or "未知用户"


def _sized(what: str, length: int | None) -> str:
    return what if length is None else f"{what}（{length} 字）"


_WEIGHT = {
    SendStatus.SENT: 0,
    SendStatus.QUEUED: 1,
    SendStatus.SENDING: 1,
    SendStatus.UNKNOWN: 2,
    SendStatus.FAILED: 3,
}


def _weight(send: Send) -> int:
    return _WEIGHT[SendStatus(send.status)]


def _part(send: Send) -> int:
    return send.part


def _line(p: Recipient, names: dict[str, str], send: Send | None) -> PersonLine:
    name = names.get(p.uid, "未知员工")
    if p.error is not None:
        return PersonLine(name, SendStatus.FAILED, p.error)
    if send is None:
        return PersonLine(name, SendStatus.QUEUED, None)
    return PersonLine(name, SendStatus(send.status), send.error)


_LOST = {
    SendStatus.UNKNOWN: "渠道未明确返回，无法确认是否送达",
    SendStatus.FAILED: "发送失败",
}


def _outcomes(sends: Iterable[Send], *, unplaced: bool) -> list[Step]:
    rows = list(sends)
    steps: list[Step] = []
    sent = [s for s in rows if s.status == SendStatus.SENT]
    waiting = [s for s in rows if s.status in (SendStatus.QUEUED, SendStatus.SENDING)]
    if sent:
        at = max((s.sent_at for s in sent if s.sent_at), default=None)
        steps.append(Step("渠道已接收", at=at))
    if waiting:
        tried = max(waiting, key=lambda s: s.attempts)
        note = f"{tried.error}；将继续重试" if tried.error else None
        steps.append(Step("等待发送", ok=tried.error is None, note=note))
    for status, text in _LOST.items():
        reasons = [s.error for s in rows if s.status == status]
        if reasons and not (unplaced and status is SendStatus.FAILED):
            note = "；".join(dict.fromkeys(r for r in reasons if r))
            steps.append(Step(text, ok=False, note=note or None))
    return steps
