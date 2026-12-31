from __future__ import annotations

import logging
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import SOURCE_LOCALE, speaking, utcnow
from atlas_servicekit import Sessions
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.service import language_of
from ..bots import (
    MessageNotConnected,
    MessageRejected,
    MessageUnavailable,
    SenderBot,
    message_client,
)
from ..db.models import Notification, NotificationDelivery
from ..params import RuntimeConfig
from ..settings import Settings
from .letter import Letter
from .preferences import NotificationSettings

__all__ = ["NotificationSender"]

logger = logging.getLogger(__name__)

_GIVE_UP = timedelta(days=1)
_FIRST_RETRY_S, _MAX_RETRY_S = 15, 1800
_ASK_AFTER_S = (10, 30, 60, 300, 900)
_MERGED_MAX = 100


class NotificationSender:
    def __init__(self, sessions: Sessions, settings: Settings, config: RuntimeConfig) -> None:
        self._sessions = sessions
        self._settings = settings
        self._config = config

    async def send(self, delivery_uuid: UUID) -> None:
        async with self._sessions() as session:
            found = await self._find(session, delivery_uuid)
            if found is None:
                return
            row, notification = found
            await self._send(session, row, notification)
            await session.commit()

    async def failed(self, delivery_uuid: UUID) -> None:
        async with self._sessions() as session:
            found = await self._find(session, delivery_uuid)
            if found is None:
                return
            row, _ = found
            now = utcnow()
            if now - row.created_at > _GIVE_UP:
                row.settle("failed", "expired")
            else:
                wait = min(_FIRST_RETRY_S * 2 ** min(row.attempts, 10), _MAX_RETRY_S)
                row.attempts += 1
                row.again(now + timedelta(seconds=wait), row.reason)
            await session.commit()

    async def ask(self, deliveries: Collection[UUID]) -> None:
        async with self._sessions() as session:
            rows = (
                await session.scalars(
                    select(NotificationDelivery).where(
                        NotificationDelivery.delivery_uuid.in_(list(deliveries)),
                        NotificationDelivery.status == "accepted",
                    )
                )
            ).all()
            try:
                told = await message_client(self._settings).delivered(
                    [r.delivery_uuid for r in rows]
                )
            except (MessageUnavailable, MessageRejected, MessageNotConnected) as exc:
                logger.warning("问不到通知送到没有：%s", exc.code)
                told = {}
            now = utcnow()
            for row in rows:
                answer = told.get(str(row.delivery_uuid), {})
                match answer.get("status"):
                    case "sent":
                        row.settle("delivered")
                    case "failed":
                        people = answer.get("people") or [answer]
                        row.settle("failed", "undelivered", str(people[0].get("reason") or ""))
                    case _:
                        self._ask_later(row, now)
            await session.commit()

    @staticmethod
    def _ask_later(row: NotificationDelivery, now: datetime) -> None:
        row.attempts += 1
        if row.attempts < len(_ASK_AFTER_S):
            row.again(now + timedelta(seconds=_ASK_AFTER_S[row.attempts]))
        else:
            row.next_at = row.lease_until = None

    async def _find(
        self, session: AsyncSession, delivery_uuid: UUID
    ) -> tuple[NotificationDelivery, Notification] | None:
        found = (
            await session.execute(
                select(NotificationDelivery, Notification)
                .join(
                    Notification,
                    Notification.notification_uuid == NotificationDelivery.notification_uuid,
                )
                .where(
                    NotificationDelivery.delivery_uuid == delivery_uuid,
                    NotificationDelivery.status == "pending",
                )
            )
        ).one_or_none()
        return (found[0], found[1]) if found is not None else None

    async def _send(
        self, session: AsyncSession, row: NotificationDelivery, notification: Notification
    ) -> None:
        if notification.dealt_with:
            row.settle("skipped", "seen")
            return
        uid, now = notification.user_uuid, utcnow()
        settings = NotificationSettings(session)
        quiet = (await settings.of(uid)).quiet
        until = quiet.until(now, await settings.timezone_of(uid)) if quiet is not None else None
        if until is not None:
            row.again(until, "quiet")
            return
        letters = [notification]
        if row.reason == "quiet":
            letters += await self._merge(session, row, uid)
        try:
            client = message_client(self._settings)
            bot = await SenderBot(session, client, self._config).of(
                notification.agent_uuid, row.channel
            )
        except MessageNotConnected:
            bot = None
        if bot is None:
            row.settle("failed", "no_bot")
            return
        with speaking(await language_of(session, uid) or SOURCE_LOCALE):
            letter = Letter.of(letters, self._settings.web_base_url)
            try:
                await client.notify(
                    row.delivery_uuid,
                    bot,
                    uid,
                    title=letter.title,
                    text=letter.text,
                    button=letter.button,
                )
            except MessageRejected as exc:
                logger.warning("消息服务没收下通知 %s：%s", row.delivery_uuid, exc.code)
                row.settle("failed", "refused", exc.message)
                return
        row.status, row.attempts = "accepted", 0
        row.again(now + timedelta(seconds=_ASK_AFTER_S[0]))

    async def _merge(
        self, session: AsyncSession, row: NotificationDelivery, uid: UUID
    ) -> Sequence[Notification]:
        d, n = NotificationDelivery, Notification
        others = (
            await session.execute(
                select(d, n)
                .join(n, n.notification_uuid == d.notification_uuid)
                .where(
                    n.user_uuid == uid,
                    d.channel == row.channel,
                    d.status == "pending",
                    d.reason == "quiet",
                    d.next_at <= utcnow(),
                    d.id != row.id,
                )
                .order_by(d.id)
                .limit(_MERGED_MAX)
            )
        ).all()
        merged = []
        for other, notification in others:
            if notification.dealt_with:
                other.settle("skipped", "seen")
            else:
                other.settle("merged")
                merged.append(notification)
        return merged
