from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Approval, Reminder, ReminderKind, Run, Thread
from ..settings import Settings

__all__ = ["ReminderFinder"]

_ACTIVE = ("queued", "running", "suspended")
_ENDED = ("succeeded", "failed", "interrupted")
_WAITING_LOOKBACK = timedelta(days=1)
_ENDED_LOOKBACK = timedelta(hours=1)
_BATCH = 200


def _unknown(subject: Any) -> ColumnElement[bool]:
    return ~select(Reminder.id).where(Reminder.subject_uuid == subject).exists()


class ReminderFinder:
    def __init__(self, sessions: Sessions, settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def find(self) -> None:
        now = utcnow()
        due = now - timedelta(seconds=self._settings.reminder_wait_s)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await self._keep(session, "waiting", await self._waiting(session, now, due), now)
                await self._keep(session, "ended", await self._ended(session, now, due), now)
                await session.commit()

    async def _waiting(
        self, session: AsyncSession, now: datetime, due: datetime
    ) -> Sequence[Row[Any]]:
        root_run = func.coalesce(Run.root_run_uuid, Run.run_uuid)
        root_thread = func.coalesce(Thread.root_thread_uuid, Thread.thread_uuid)
        found = await session.execute(
            select(
                Approval.approval_uuid,
                root_run,
                root_thread,
                Thread.created_by_uuid,
                Approval.tenant_uuid,
            )
            .join(Run, Run.run_uuid == Approval.run_uuid)
            .join(Thread, Thread.thread_uuid == Run.thread_uuid)
            .where(
                Run.status.in_(_ACTIVE),
                Approval.status == "pending",
                Approval.created_at <= due,
                Approval.created_at > now - _WAITING_LOOKBACK,
                Thread.source_app.is_(None),
                Thread.scheduled_task_uuid.is_(None),
                Thread.status == "active",
                _unknown(Approval.approval_uuid),
            )
            .order_by(Approval.id)
            .limit(_BATCH)
        )
        return found.all()

    async def _ended(
        self, session: AsyncSession, now: datetime, due: datetime
    ) -> Sequence[Row[Any]]:
        least = timedelta(seconds=self._settings.reminder_min_run_s)
        found = await session.execute(
            select(
                Run.run_uuid, Run.run_uuid, Run.thread_uuid, Thread.created_by_uuid, Run.tenant_uuid
            )
            .join(Thread, Thread.thread_uuid == Run.thread_uuid)
            .where(
                Run.finished_at <= due,
                Run.finished_at > now - _ENDED_LOOKBACK,
                Run.finished_at - Run.started_at >= least,
                Run.status.in_(_ENDED),
                Run.parent_run_uuid.is_(None),
                Thread.parent_thread_uuid.is_(None),
                Thread.source_app.is_(None),
                Thread.scheduled_task_uuid.is_(None),
                Thread.status == "active",
                _unknown(Run.run_uuid),
            )
            .order_by(Run.id)
            .limit(_BATCH)
        )
        return found.all()

    async def _keep(
        self, session: AsyncSession, kind: ReminderKind, found: Sequence[Row[Any]], now: datetime
    ) -> None:
        if not found:
            return
        told: set[UUID] = set()
        rows = []
        for subject, run, thread, uid, tenant in found:
            merged = run in told
            told.add(run)
            rows.append(
                {
                    "tenant_uuid": tenant,
                    "reminder_uuid": uuid7(),
                    "kind": kind,
                    "subject_uuid": subject,
                    "run_uuid": run,
                    "thread_uuid": thread,
                    "user_uuid": uid,
                    "status": "skipped" if merged else "pending",
                    "reason": "merged" if merged else None,
                    "next_at": None if merged else now,
                }
            )
        await session.execute(
            insert(Reminder).values(rows).on_conflict_do_nothing(constraint="uk_reminder_subject")
        )
