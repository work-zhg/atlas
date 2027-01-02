from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from atlas_base import dump_text
from atlas_servicekit import affected
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AgentVersion, Message, Run, Thread
from .ledger import SPOKEN
from .run import (
    _LEASED,
    _UNFINISHED,
    SUSPENDED_STATUSES,
    LeaseLost,
    _held_by,
    _usage_increments,
)

_UNCLAIMED = (*SUSPENDED_STATUSES, "queued")


class RunRecordRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load_for_execution(self, run_id: UUID) -> tuple[Run, Thread, AgentVersion] | None:
        stmt = (
            select(Run, Thread, AgentVersion)
            .join(AgentVersion, AgentVersion.agent_version_uuid == Run.agent_version_uuid)
            .join(Thread, Thread.thread_uuid == Run.thread_uuid)
            .where(Run.run_uuid == run_id)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return (row[0], row[1], row[2]) if row else None

    async def locale(self, run_id: UUID) -> str | None:
        return await self._session.scalar(select(Run.locale).where(Run.run_uuid == run_id))

    async def mark_running(self, run_id: UUID) -> None:
        await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id)
            .values(
                status="running",
                started_at=func.coalesce(Run.started_at, datetime.now(UTC)),
            )
        )

    async def lock_unclaimed(self, run_id: UUID) -> Run | None:
        stmt = (
            select(Run).where(Run.run_uuid == run_id, Run.status.in_(_UNCLAIMED)).with_for_update()
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def lock_unfinished(self, thread_id: UUID) -> Run | None:
        stmt = (
            select(Run)
            .where(Run.thread_uuid == thread_id, Run.status.in_(_UNFINISHED))
            .order_by(Run.id.desc())
            .limit(1)
            .with_for_update()
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def hold(self, run_id: UUID, *, owner: str) -> None:
        held = select(Run.id).where(Run.run_uuid == run_id, *_held_by(owner)).with_for_update()
        if await self._session.scalar(held) is None:
            raise LeaseLost(run_id)

    async def finish(
        self,
        run_id: UUID,
        *,
        status: str,
        last_seq: int,
        usage: dict[str, int],
        error_kind: str | None = None,
        error_message: str | None = None,
        owner: str | None = None,
    ) -> None:
        result = await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id, *_held_by(owner))
            .values(
                status=status,
                last_seq=last_seq,
                error_kind=error_kind,
                error_message=error_message,
                error_message_text=dump_text(error_message),
                **_usage_increments(usage),
                finished_at=datetime.now(UTC),
                lease_until=None,
                waiting_on=None,
                awaiting_user=False,
            )
        )
        if owner is not None and not affected(result):
            raise LeaseLost(run_id)

    async def suspend(
        self,
        run_id: UUID,
        *,
        last_seq: int,
        usage: dict[str, int],
        waiting_on: dict[str, dict[str, str]] | None = None,
        owner: str | None = None,
    ) -> None:
        result = await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id, *_held_by(owner))
            .values(
                status="suspended",
                last_seq=last_seq,
                waiting_on=waiting_on or None,
                awaiting_user=False,
                **_usage_increments(usage),
                owner=None,
                lease_until=None,
            )
        )
        if owner is not None and not affected(result):
            raise LeaseLost(run_id)

    async def set_awaiting_user(self, run_id: UUID, *, waiting: bool) -> None:
        await self._session.execute(
            update(Run).where(Run.run_uuid == run_id).values(awaiting_user=waiting)
        )

    async def checkpoint(
        self,
        run_id: UUID,
        *,
        owner: str,
        last_seq: int,
        progressed: bool = False,
        usage: dict[str, int] | None = None,
    ) -> None:
        result = await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id, Run.owner == owner, Run.status.in_(_LEASED))
            .values(
                last_seq=func.greatest(Run.last_seq, last_seq),
                **({"stalled_takeovers": 0} if progressed else {}),
                **_usage_increments(usage or {}),
            )
        )
        if not affected(result):
            raise LeaseLost(run_id)

    async def next_seq(self, run_id: UUID) -> int:
        stmt = (
            update(Run)
            .where(Run.run_uuid == run_id)
            .values(last_seq=Run.last_seq + 1)
            .returning(Run.last_seq)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def touch_thread(self, thread_id: UUID, *, latest_state: dict | None = None) -> None:
        values: dict = {
            "updated_at": func.now(),
            "message_count": (
                select(func.count())
                .select_from(Message)
                .where(Message.thread_uuid == thread_id, Message.kind.in_(SPOKEN))
                .scalar_subquery()
            ),
        }
        if latest_state is not None:
            values["latest_state"] = latest_state
        await self._session.execute(
            update(Thread).where(Thread.thread_uuid == thread_id).values(**values)
        )
