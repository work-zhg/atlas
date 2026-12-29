from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from atlas_base import dump_text, utcnow, uuid7
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..process.models import Process, ProcessEvent, ProcessNode
from .models import ChannelBinding, Notification, NotifyCursor, TeamChannel

__all__ = ["InboxRepository", "Notice"]

SAVE_ROWS = 1000


@dataclass(frozen=True)
class Notice:
    tenant_uuid: UUID
    uid: UUID
    process_uuid: UUID
    team_uuid: UUID
    event_id: int
    text: str
    link: str


class InboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: TeamChannel | ChannelBinding) -> None:
        self._session.add(row)

    async def flush(self) -> None:
        await self._session.flush()

    async def notifications(
        self,
        uid: UUID,
        *,
        unread_only: bool,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[Notification]:
        stmt = select(Notification).where(Notification.uid == uid)
        if after is not None:
            at, last = after
            stmt = stmt.where(
                or_(
                    Notification.updated_at < at,
                    and_(Notification.updated_at == at, Notification.uuid < last),
                )
            )
        if unread_only:
            stmt = stmt.where(Notification.read_at.is_(None))
        return list(
            await self._session.scalars(
                stmt.order_by(Notification.updated_at.desc(), Notification.uuid.desc()).limit(limit)
            )
        )

    async def unread(self, uid: UUID) -> int:
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.uid == uid, Notification.read_at.is_(None))
            )
            or 0
        )

    async def mark_read(self, uid: UUID, ids: Collection[UUID] | None) -> None:
        stmt = update(Notification).where(Notification.uid == uid, Notification.read_at.is_(None))
        if ids:
            stmt = stmt.where(Notification.uuid.in_(ids))
        await self._session.execute(stmt.values(read_at=utcnow()))

    async def add_notifications(self, notices: Sequence[Notice]) -> None:
        for i in range(0, len(notices), SAVE_ROWS):
            await self._upsert(notices[i : i + SAVE_ROWS])

    async def _upsert(self, notices: Sequence[Notice]) -> None:
        now = utcnow()
        stmt = insert(Notification).values(
            [
                {
                    "uuid": uuid7(),
                    "tenant_uuid": n.tenant_uuid,
                    "uid": n.uid,
                    "process_uuid": n.process_uuid,
                    "text": n.text[:300],
                    "text_text": dump_text(n.text),
                    "link": n.link,
                    "event_id": n.event_id,
                    "created_at": now,
                    "updated_at": now,
                }
                for n in notices
            ]
        )
        await self._session.execute(
            stmt.on_conflict_do_update(
                constraint="uq_tf_notification_process",
                set_={
                    "text": stmt.excluded.text,
                    "text_text": stmt.excluded.text_text,
                    "link": stmt.excluded.link,
                    "event_id": stmt.excluded.event_id,
                    "updated_at": stmt.excluded.updated_at,
                    "read_at": None,
                },
                where=Notification.__table__.c.event_id < stmt.excluded.event_id,
            )
        )

    async def lock_cursor(self, name: str) -> NotifyCursor | None:
        await self._session.execute(
            insert(NotifyCursor).values(name=name, last_event_id=0).on_conflict_do_nothing()
        )
        await self._session.commit()
        return await self._session.scalar(
            select(NotifyCursor).where(NotifyCursor.name == name).with_for_update(skip_locked=True)
        )

    async def events_after(self, event_id: int, limit: int) -> list[ProcessEvent]:
        return list(
            await self._session.scalars(
                select(ProcessEvent)
                .where(ProcessEvent.id > event_id)
                .order_by(ProcessEvent.id)
                .limit(limit)
            )
        )

    async def processes(self, uuids: Collection[UUID]) -> dict[UUID, Process]:
        rows = await self._session.scalars(select(Process).where(Process.uuid.in_(uuids)))
        return {p.uuid: p for p in rows}

    async def node_names(self, process_uuids: Collection[UUID]) -> dict[tuple[UUID, str], str]:
        rows = await self._session.execute(
            select(ProcessNode.process_uuid, ProcessNode.node_id, ProcessNode.name).where(
                ProcessNode.process_uuid.in_(process_uuids)
            )
        )
        return {(process, node): name for process, node, name in rows}

    async def channels(self, team_uuids: Collection[UUID]) -> dict[UUID, TeamChannel]:
        rows = await self._session.scalars(
            select(TeamChannel).where(TeamChannel.team_uuid.in_(team_uuids))
        )
        return {t.team_uuid: t for t in rows}

    async def bindings(
        self, uids: Collection[UUID], channels: Collection[str] | None = None
    ) -> list[ChannelBinding]:
        stmt = select(ChannelBinding).where(ChannelBinding.uid.in_(uids))
        if channels is not None:
            stmt = stmt.where(ChannelBinding.channel.in_(channels))
        return list(await self._session.scalars(stmt))

    async def remove(self, binding: ChannelBinding) -> None:
        await self._session.delete(binding)
        await self._session.flush()
