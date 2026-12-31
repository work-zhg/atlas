from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Notification, NotificationDelivery, NotificationKind
from ..db.session import fetch_one

__all__ = ["Outbox"]


class Outbox:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def collecting(self, source: UUID) -> Notification | None:
        return await fetch_one(
            self._session,
            Notification,
            Notification.source_uuid == source,
            Notification.sent_at.is_(None),
        )

    def keep(self, notification: Notification) -> Notification:
        self._session.add(notification)
        return notification

    async def send(self, notification: Notification, channels: Collection[str]) -> None:
        now = utcnow()
        notification.sent_at = now
        self._session.add(notification)
        await self._session.flush()
        self._session.add_all(
            NotificationDelivery(
                notification_uuid=notification.notification_uuid,
                channel=channel,
                status="pending",
                next_at=now,
            )
            for channel in dict.fromkeys(channels)
        )

    async def unsettled(self, source: UUID, kind: NotificationKind) -> Notification | None:
        return await self._session.scalar(
            select(Notification)
            .where(
                Notification.source_uuid == source,
                Notification.kind == kind,
                Notification.settled_at.is_(None),
            )
            .order_by(Notification.id.desc())
            .limit(1)
        )

    async def settle(self, notification_uuid: UUID, at: datetime) -> None:
        await self._session.execute(
            update(Notification)
            .where(
                Notification.notification_uuid == notification_uuid,
                Notification.settled_at.is_(None),
            )
            .values(settled_at=at)
        )

    async def settle_from(self, sources: Select[tuple[UUID]], at: datetime) -> None:
        await self._session.execute(
            update(Notification)
            .where(
                Notification.source_uuid.in_(sources),
                Notification.kind != "result",
                Notification.settled_at.is_(None),
            )
            .values(settled_at=at)
            .execution_options(synchronize_session=False)
        )
