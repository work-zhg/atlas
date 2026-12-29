from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.messages import KIND_CHAT
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Message, Run
from ..db.session import fetch_one

_TERMINAL = ("succeeded", "failed", "cancelled", "interrupted")

_RUNNING = ("queued", "running")

SUSPENDED_STATUSES = ("suspended",)
_SUSPENDED = SUSPENDED_STATUSES


_UNFINISHED = (*_RUNNING, *_SUSPENDED)

_LEASED = ("running",)


class LeaseLost(RuntimeError):
    def __init__(self, run_id: UUID) -> None:
        super().__init__(f"run {run_id} 的租约已不在本实例")
        self.run_id = run_id


def _held_by(owner: str | None) -> tuple[Any, ...]:
    if owner is None:
        return ()
    return (Run.owner == owner, Run.status.in_(_LEASED))


_ARCHIVED_EXCLUDED: frozenset[EventType] = frozenset()


def _wait_reasons(status: str, waiting_on: Any) -> set[str]:
    if status not in _SUSPENDED or not isinstance(waiting_on, dict):
        return set()
    return {str(w.get("reason")) for w in waiting_on.values() if isinstance(w, dict)}


def _usage_increments(usage: dict[str, int]) -> dict[str, Any]:
    return {
        "input_tokens": Run.input_tokens + usage.get("input_tokens", 0),
        "output_tokens": Run.output_tokens + usage.get("output_tokens", 0),
        "cache_read_tokens": Run.cache_read_tokens + usage.get("cache_read", 0),
        "thinking_tokens": Run.thinking_tokens + usage.get("thinking_tokens", 0),
        "total_tokens": Run.total_tokens + usage.get("total_tokens", 0),
        "step_count": Run.step_count + usage.get("steps", 0),
    }


class RunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, run_id: UUID) -> Run | None:
        return await fetch_one(self._session, Run, Run.run_uuid == run_id)

    async def get_many(self, run_ids: Iterable[UUID]) -> dict[UUID, Run]:
        ids = set(run_ids)
        if not ids:
            return {}
        rows = await self._session.scalars(select(Run).where(Run.run_uuid.in_(ids)))
        return {row.run_uuid: row for row in rows}

    async def history(
        self,
        thread_id: UUID,
        *,
        after: datetime | None = None,
        limit: int = 2_000,
    ) -> list[Message]:
        stmt = select(Message).where(Message.thread_uuid == thread_id)
        if after is not None:
            stmt = stmt.where(Message.created_at > after)
        stmt = stmt.order_by(Message.created_at.desc()).limit(limit)
        rows = list((await self._session.execute(stmt)).scalars())
        return list(reversed(rows))

    async def last_before(self, thread_id: UUID, message_id: UUID) -> datetime | None:
        first = (
            select(Message.created_at)
            .where(Message.thread_uuid == thread_id, Message.message_uuid == message_id)
            .scalar_subquery()
        )
        stmt = select(func.max(Message.created_at)).where(
            Message.thread_uuid == thread_id, Message.created_at < first
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def user_inputs(self, thread_id: UUID, *, limit: int = 100) -> list[Message]:
        stmt = (
            select(Message)
            .where(
                Message.thread_uuid == thread_id,
                Message.role == "user",
                Message.kind == KIND_CHAT,
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        rows = list((await self._session.execute(stmt)).scalars())
        return list(reversed(rows))

    async def active_run_of(self, thread_id: UUID) -> UUID | None:
        stmt = (
            select(Run.run_uuid)
            .where(Run.thread_uuid == thread_id, Run.status.in_(_UNFINISHED))
            .order_by(Run.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalars().one_or_none()

    async def activity_of(
        self, thread_ids: Sequence[UUID]
    ) -> dict[UUID, tuple[bool, datetime | None]]:
        if not thread_ids:
            return {}
        stmt = (
            select(
                Run.thread_uuid,
                func.sum(case((Run.status.in_(_UNFINISHED), 1), else_=0)),
                func.max(Run.finished_at),
            )
            .where(Run.thread_uuid.in_(thread_ids))
            .group_by(Run.thread_uuid)
        )
        return {t: (n > 0, at) for t, n, at in (await self._session.execute(stmt)).all()}

    async def latest_runs_of(self, thread_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        if not thread_ids:
            return {}
        latest = (
            select(Run.thread_uuid, func.max(Run.created_at).label("at"))
            .where(Run.thread_uuid.in_(thread_ids))
            .group_by(Run.thread_uuid)
            .subquery()
        )
        rows = (
            await self._session.execute(
                select(
                    Run.run_uuid, Run.thread_uuid, Run.status, Run.waiting_on, Run.awaiting_user
                ).join(
                    latest,
                    (Run.thread_uuid == latest.c.thread_uuid) & (Run.created_at == latest.c.at),
                )
            )
        ).all()
        out: dict[UUID, dict[str, Any]] = {}
        for run_id, thread_id, status, waiting_on, awaiting_user in rows:
            reasons = sorted(_wait_reasons(status, waiting_on))
            out[thread_id] = {
                "id": run_id,
                "status": status,
                "waiting": reasons,
                "needs_approval": awaiting_user or "approval" in reasons,
            }
        parents = {v["id"]: tid for tid, v in out.items() if v["status"] in _SUSPENDED}
        if parents:
            children = (
                await self._session.execute(
                    select(
                        Run.parent_run_uuid, Run.status, Run.waiting_on, Run.awaiting_user
                    ).where(Run.parent_run_uuid.in_(list(parents)), Run.status.in_(_UNFINISHED))
                )
            ).all()
            for parent_id, status, waiting_on, awaiting_user in children:
                if awaiting_user or "approval" in _wait_reasons(status, waiting_on):
                    out[parents[parent_id]]["needs_approval"] = True
        return out

    async def last_assistant_content(self, thread_id: UUID) -> list | None:
        stmt = (
            select(Message.content)
            .where(
                Message.thread_uuid == thread_id,
                Message.role == "assistant",
                Message.kind == KIND_CHAT,
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalars().one_or_none()

    async def run_outputs(self, run_ids: Iterable[UUID]) -> dict[UUID, tuple[str, int]]:
        ids = set(run_ids)
        if not ids:
            return {}
        stmt = (
            select(Message.run_uuid, Message.content)
            .where(
                Message.run_uuid.in_(ids),
                Message.role == "assistant",
                Message.kind == KIND_CHAT,
            )
            .order_by(Message.created_at, Message.id)
        )
        out: dict[UUID, tuple[str, int]] = {}
        for run_id, content in await self._session.execute(stmt):
            last_text, tool_calls = out.get(run_id, ("", 0))
            blocks = content if isinstance(content, list) else []
            tool_calls += sum(
                1 for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"
            )
            text = "".join(
                str(b.get("text") or "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            out[run_id] = (text or last_text, tool_calls)
        return out

    async def count_active_subruns(self) -> int:
        stmt = (
            select(func.count())
            .select_from(Run)
            .where(Run.parent_run_uuid.isnot(None), Run.status.in_(_RUNNING))
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def count_subruns_in_tree(self, root_run_id: UUID) -> int:
        stmt = select(func.count()).select_from(Run).where(Run.root_run_uuid == root_run_id)
        return int((await self._session.execute(stmt)).scalar_one())

    async def create(
        self,
        *,
        thread_id: UUID,
        agent_version_id: UUID,
        run_id: UUID | None = None,
        parent_run_id: UUID | None = None,
        root_run_id: UUID | None = None,
        depth: int = 0,
        created_by: UUID | None = None,
        auth_uid: UUID | None = None,
        auth_subject: str | None = None,
        approval_mode: str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
    ) -> Run:
        run = Run(
            thread_uuid=thread_id,
            agent_version_uuid=agent_version_id,
            parent_run_uuid=parent_run_id,
            root_run_uuid=root_run_id,
            depth=depth,
            created_by_uuid=created_by,
            auth_uid=auth_uid or created_by,
            auth_subject=auth_subject,
            status="queued",
            queued_at=utcnow(),
            approval_mode=approval_mode,
            locale=locale,
            timezone=timezone,
        )
        if run_id is not None:
            run.run_uuid = run_id
        self._session.add(run)
        await self._session.flush()
        await self._session.refresh(run)
        return run
