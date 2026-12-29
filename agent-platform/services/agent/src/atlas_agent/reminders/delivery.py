from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from atlas_base import SOURCE_LOCALE, speaking, utcnow
from atlas_servicekit import Sessions
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.service import language_of
from ..bots import MessageClient, MessageRejected, MessageUnavailable, message_client
from ..db.models import Agent, AgentBot, Approval, Reminder, ReminderReason, Run, Thread
from ..db.session import fetch_one
from ..params import RuntimeConfig
from ..settings import Settings
from .preferences import ReminderPreferences
from .viewing import Viewing
from .wording import Wording

__all__ = ["ReminderDelivery"]

logger = logging.getLogger(__name__)

_GIVE_UP = timedelta(days=1)
_FIRST_RETRY_S, _MAX_RETRY_S = 15, 1800
_PAGE_TOLD_BEFORE_SAVED = timedelta(seconds=5)


class ReminderDelivery:
    def __init__(
        self, sessions: Sessions, settings: Settings, config: RuntimeConfig, viewing: Viewing
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._config = config
        self._viewing = viewing

    async def deliver(self, reminder_uuid: UUID) -> None:
        async with self._sessions() as session:
            row = await fetch_one(session, Reminder, Reminder.reminder_uuid == reminder_uuid)
            if row is None or row.status != "pending":
                return
            try:
                with speaking(await language_of(session, row.user_uuid) or SOURCE_LOCALE):
                    skipped = await self._send(session, row)
            except MessageUnavailable:
                self._put_off(row)
            except MessageRejected as exc:
                logger.warning("消息服务没收下提醒 %s：%s", reminder_uuid, exc.code)
                self._settle(row, "refused")
            else:
                self._settle(row, skipped)
            await session.commit()

    async def failed(self, reminder_uuid: UUID) -> None:
        async with self._sessions() as session:
            row = await fetch_one(session, Reminder, Reminder.reminder_uuid == reminder_uuid)
            if row is not None and row.status == "pending":
                self._put_off(row)
                await session.commit()

    def _put_off(self, row: Reminder) -> None:
        now = utcnow()
        if now - row.created_at > _GIVE_UP:
            self._settle(row, "expired")
            return
        wait = min(_FIRST_RETRY_S * 2 ** min(row.attempts, 10), _MAX_RETRY_S)
        row.attempts += 1
        row.next_at, row.lease_until = now + timedelta(seconds=wait), None

    @staticmethod
    def _settle(row: Reminder, skipped: ReminderReason | None) -> None:
        row.status = "skipped" if skipped else "sent"
        row.reason = skipped
        row.next_at = row.lease_until = None

    async def _send(self, session: AsyncSession, row: Reminder) -> ReminderReason | None:
        if not (await ReminderPreferences(session).of(row.user_uuid)).wants(row.kind):
            return "off"
        found = (
            await session.execute(
                select(Run, Thread, Agent)
                .join(Thread, Thread.thread_uuid == Run.thread_uuid)
                .join(Agent, Agent.agent_uuid == Thread.agent_uuid)
                .where(Run.run_uuid == row.run_uuid)
            )
        ).one_or_none()
        if found is None or found[1].status != "active":
            return "gone"
        run, thread, agent = found
        wording = Wording(self._settings.web_base_url, thread, agent)
        if row.kind == "waiting":
            pending = await self._pending(session, run.run_uuid)
            if not pending:
                return "handled"
            title, text, button = wording.waiting(pending)
        else:
            if await self._seen(session, row, run):
                return "seen"
            title, text, button = wording.ended(run)
        client = message_client(self._settings)
        bot = await self._bot(session, client, agent.agent_uuid)
        if bot is None:
            return "no_bot"
        await client.notify(
            row.reminder_uuid, bot, row.user_uuid, title=title, text=text, button=button
        )
        return None

    async def _pending(self, session: AsyncSession, run_uuid: UUID) -> Sequence[Approval]:
        return (
            await session.scalars(
                select(Approval)
                .join(Run, Run.run_uuid == Approval.run_uuid)
                .where(
                    or_(Run.run_uuid == run_uuid, Run.root_run_uuid == run_uuid),
                    Approval.status == "pending",
                )
                .order_by(Approval.id)
            )
        ).all()

    async def _seen(self, session: AsyncSession, row: Reminder, run: Run) -> bool:
        later = await session.scalar(
            select(Run.run_uuid).where(Run.thread_uuid == run.thread_uuid, Run.id > run.id).limit(1)
        )
        if later is not None:
            return True
        viewed = await self._viewing.last(row.thread_uuid, row.user_uuid)
        if viewed is None or run.finished_at is None:
            return False
        return viewed >= run.finished_at - _PAGE_TOLD_BEFORE_SAVED

    async def _bot(self, session: AsyncSession, client: MessageClient, agent: UUID) -> UUID | None:
        default = await self._config.default_agent_id()
        owners = [agent] if default in (None, agent) else [agent, default]
        rows = (
            await session.scalars(
                select(AgentBot).where(AgentBot.agent_uuid.in_(owners)).order_by(AgentBot.id)
            )
        ).all()
        live = await client.bots([b.bot_uuid for b in rows])
        ready = [b for b in rows if live.get(str(b.bot_uuid), {}).get("status") == "ready"]
        own = [b for b in ready if b.agent_uuid == agent]
        return next((b.bot_uuid for b in (*own, *ready)), None)
