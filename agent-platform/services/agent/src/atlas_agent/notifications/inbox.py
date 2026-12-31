from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Notification, NotificationDelivery, NotificationKind

__all__ = ["Inbox", "InboxPage", "Posted"]


@dataclass(frozen=True)
class Posted:
    notification: Notification
    deliveries: Sequence[NotificationDelivery]


@dataclass(frozen=True)
class InboxPage:
    posted: Sequence[Posted]
    total: int


class Inbox:
    def __init__(self, session: AsyncSession, owner: UUID) -> None:
        self._session = session
        self._mine = (Notification.user_uuid == owner, Notification.sent_at.is_not(None))

    async def page(
        self,
        *,
        kind: NotificationKind | None = None,
        unread: bool = False,
        sources: Select[tuple[UUID]] | None = None,
        page: int,
        size: int,
    ) -> InboxPage:
        where = [*self._mine]
        if kind is not None:
            where.append(Notification.kind == kind)
        if unread:
            where.append(Notification.read_at.is_(None))
        if sources is not None:
            where.append(Notification.source_uuid.in_(sources))
        total = await self._session.scalar(select(func.count(Notification.id)).where(*where))
        rows = (
            await self._session.scalars(
                select(Notification)
                .where(*where)
                .order_by(Notification.id.desc())
                .limit(size)
                .offset((page - 1) * size)
            )
        ).all()
        return InboxPage(await self._with_deliveries(rows), total or 0)

    async def _with_deliveries(self, rows: Sequence[Notification]) -> list[Posted]:
        if not rows:
            return []
        by: dict[UUID, list[NotificationDelivery]] = {n.notification_uuid: [] for n in rows}
        found = await self._session.scalars(
            select(NotificationDelivery)
            .where(NotificationDelivery.notification_uuid.in_(list(by)))
            .order_by(NotificationDelivery.id)
        )
        for delivery in found:
            by[delivery.notification_uuid].append(delivery)
        return [Posted(n, by[n.notification_uuid]) for n in rows]

    async def unread(self) -> int:
        stmt = select(func.count(Notification.id)).where(
            *self._mine, Notification.read_at.is_(None)
        )
        return await self._session.scalar(stmt) or 0

    async def read(self, ids: Collection[UUID] | None) -> None:
        among = () if ids is None else (Notification.notification_uuid.in_(list(ids)),)
        await self._session.execute(
            update(Notification)
            .where(*self._mine, Notification.read_at.is_(None), *among)
            .values(read_at=utcnow())
        )
