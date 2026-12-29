from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import and_, delete, or_, select

from ..db.models import BotConversation, BotInbox
from ..i18n import t
from ..stream.relay import EventRelay
from .conversation import Again, BotConversations
from .news import RunNews

__all__ = ["BotConversationsJob", "BotInboxCleanupJob"]

logger = logging.getLogger(__name__)

_BATCH = 20
_LEASE = timedelta(seconds=120)
_KEEP = timedelta(days=3)


class BotConversationsJob(Job):
    type = "agent.bot_conversations"
    description = t("job.botChats")

    def __init__(
        self, sessions: Sessions, conversations: BotConversations, relay: EventRelay
    ) -> None:
        self._sessions = sessions
        self._conversations = conversations
        self._news = RunNews(relay, self.wake)

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        while claimed := await self._claim():
            # 逐个：各是不同企业、不同会话，各开各的事务；一批最多 20 个
            await asyncio.gather(*(self._one(key, tenant) for key, tenant in claimed))

    async def wake(self, conversation_uuid: UUID) -> None:
        early = True
        while claimed := await self._claim(conversation_uuid, early=early):
            early = False
            await self._one(*claimed[0])

    async def stop(self) -> None:
        await self._news.stop()

    async def _claim(
        self, only: UUID | None = None, *, early: bool = False
    ) -> list[tuple[UUID, UUID]]:
        now = utcnow()
        c = BotConversation
        due = c.next_at.is_not(None) if early else c.next_at <= now
        among = () if only is None else (c.conversation_uuid == only,)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = list(
                    await session.scalars(
                        select(c)
                        .where(
                            or_(
                                and_(due, c.lease_until.is_(None)),
                                c.lease_until < now,
                            ),
                            *among,
                        )
                        .order_by(c.id)
                        .limit(_BATCH)
                        .with_for_update(skip_locked=True)
                    )
                )
                for row in rows:
                    row.next_at, row.lease_until = None, now + _LEASE
                claimed = [(row.conversation_uuid, row.tenant_uuid) for row in rows]
                await session.commit()
        return claimed

    async def _one(self, key: UUID, tenant: UUID) -> None:
        with TenantScope.enter(tenant):
            try:
                again = await self._conversations.step(key)
            except Exception:
                logger.exception("机器人会话 %s 这一步没走成，稍后再来", key)
                try:
                    again = Again(await self._conversations.failed(key))
                except Exception:
                    logger.exception("机器人会话 %s 记不下出错", key)
                    again = Again(60.0)
            await self._give_back(key, None if again is None else again.after_s)
        if again is not None and again.expected is not None:
            self._news.expect(key, again.expected, within_s=again.after_s)
        else:
            self._news.forget(key)

    async def _give_back(self, key: UUID, again: float | None) -> None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(BotConversation)
                .where(BotConversation.conversation_uuid == key)
                .with_for_update()
            )
            if row is None:
                return
            row.lease_until = None
            if again is not None:
                at = utcnow() + timedelta(seconds=again)
                row.next_at = at if row.next_at is None else min(row.next_at, at)
            await session.commit()


class BotInboxCleanupJob(Job):
    type = "agent.bot_inbox_cleanup"
    description = t("job.botCleanup")

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await session.execute(
                    delete(BotInbox).where(BotInbox.handled_at < utcnow() - _KEEP)
                )
                await session.commit()
