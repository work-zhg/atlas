from __future__ import annotations

import builtins
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from atlas_base import uuid7
from atlas_engine.contracts.messages import KIND_CHAT, StoredMessage
from atlas_servicekit import affected
from sqlalchemy import Text, and_, cast, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from ..db.models import Agent, Message, Run, Thread
from ..db.session import fetch_one
from ..domain.workspace_layout import DEFAULT_WORKSPACE_DIR

_AGENT_BRIEF = (Agent.agent_uuid, Agent.slug, Agent.name, Agent.avatar_key, Agent.status)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ThreadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def by_id(self, thread_id: UUID) -> Thread | None:
        return await fetch_one(self._session, Thread, Thread.thread_uuid == thread_id)

    async def by_ids(self, thread_ids: Iterable[UUID]) -> dict[UUID, Thread]:
        ids = set(thread_ids)
        if not ids:
            return {}
        rows = await self._session.scalars(select(Thread).where(Thread.thread_uuid.in_(ids)))
        return {row.thread_uuid: row for row in rows}

    async def get(self, thread_id: UUID) -> tuple[Thread, Agent] | None:
        stmt = (
            select(Thread, Agent)
            .join(Agent, Agent.agent_uuid == Thread.agent_uuid)
            .where(Thread.thread_uuid == thread_id)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return (row[0], row[1]) if row else None

    async def list(
        self,
        *,
        owner: UUID | None = None,
        status: str | None = None,
        cursor: tuple[datetime, UUID] | None = None,
        limit: int = 30,
        q: str | None = None,
        origin: str | None = None,
    ) -> builtins.list[tuple[Thread, Agent]]:
        stmt = (
            select(Thread, Agent)
            .join(Agent, Agent.agent_uuid == Thread.agent_uuid)
            .where(Thread.parent_thread_uuid.is_(None))
            .options(load_only(*_AGENT_BRIEF, raiseload=True))
        )
        if owner is not None:
            stmt = stmt.where(Thread.created_by_uuid == owner)
        if origin == "direct":
            stmt = stmt.where(Thread.source_app.is_(None), Thread.scheduled_task_uuid.is_(None))
        elif origin == "app":
            stmt = stmt.where(Thread.source_app.is_not(None))
        if q and (kw := q.strip()):
            like = f"%{_escape_like(kw)}%"
            said = (
                select(Message.id)
                .where(
                    Message.thread_uuid == Thread.thread_uuid,
                    Message.kind == KIND_CHAT,
                    cast(Message.content, Text).ilike(like, escape="\\"),
                )
                .exists()
            )
            stmt = stmt.where(
                or_(
                    Thread.title.ilike(like, escape="\\"),
                    Agent.name.ilike(like, escape="\\"),
                    said,
                )
            )
        if status:
            stmt = stmt.where(Thread.status == status)
        else:
            stmt = stmt.where(Thread.status != "preview")
        if cursor is not None:
            ts, last_id = cursor
            stmt = stmt.where(
                or_(
                    Thread.updated_at < ts,
                    and_(Thread.updated_at == ts, Thread.thread_uuid < last_id),
                )
            )
        stmt = stmt.order_by(Thread.updated_at.desc(), Thread.thread_uuid.desc()).limit(limit)
        return [(r[0], r[1]) for r in (await self._session.execute(stmt)).all()]

    async def list_messages(
        self,
        thread_id: UUID,
        *,
        cursor: tuple[datetime, UUID] | None = None,
        limit: int = 50,
    ) -> builtins.list[Message]:
        stmt = select(Message).where(Message.thread_uuid == thread_id, Message.kind == KIND_CHAT)
        if cursor is not None:
            ts, last_id = cursor
            stmt = stmt.where(
                or_(
                    Message.created_at < ts,
                    and_(Message.created_at == ts, Message.message_uuid < last_id),
                )
            )
        stmt = stmt.order_by(Message.created_at.desc(), Message.message_uuid.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars())

    async def using_workspace(
        self, owner: UUID, paths: builtins.list[str]
    ) -> builtins.list[tuple[Thread, bool]]:
        from .run import _UNFINISHED

        if not paths:
            return []
        scope = Thread.owner_uuid == owner
        if "" not in paths:
            scope = and_(
                scope,
                or_(
                    Thread.workspace_dir.in_(paths),
                    *(Thread.workspace_dir.startswith(f"{p}/", autoescape=True) for p in paths),
                ),
            )
        rows = (
            await self._session.execute(
                select(Thread.thread_uuid, Thread.root_thread_uuid).where(
                    scope, Thread.status != "preview"
                )
            )
        ).all()
        if not rows:
            return []
        busy_threads = set(
            (
                await self._session.execute(
                    select(Run.thread_uuid).where(
                        Run.thread_uuid.in_([r.thread_uuid for r in rows]),
                        Run.status.in_(_UNFINISHED),
                    )
                )
            ).scalars()
        )
        busy_roots = {
            r.root_thread_uuid or r.thread_uuid for r in rows if r.thread_uuid in busy_threads
        }
        roots = (
            await self._session.execute(
                select(Thread)
                .where(scope, Thread.status != "preview", Thread.parent_thread_uuid.is_(None))
                .order_by(Thread.updated_at.desc())
            )
        ).scalars()
        return [(t, t.thread_uuid in busy_roots) for t in roots]

    async def live_ids(self) -> builtins.list[UUID]:
        from .run import _UNFINISHED

        unfinished = select(Run.thread_uuid).where(Run.status.in_(_UNFINISHED))
        stmt = select(Thread.thread_uuid).where(
            or_(Thread.status != "archived", Thread.thread_uuid.in_(unfinished))
        )
        return list((await self._session.execute(stmt)).scalars())

    async def create(
        self,
        *,
        agent_id: UUID,
        title: str,
        created_by: UUID,
        parent_thread_id: UUID | None = None,
        subagent_name: str | None = None,
        status: str = "active",
        source_app: str | None = None,
        memory: str = "on",
        workspace_dir: str | None = None,
        owner: tuple[UUID, str] | None = None,
        app_workspace: UUID | None = None,
        platform_services: Sequence[str] = (),
        scheduled_task: UUID | None = None,
    ) -> Thread:
        owner_uuid, owner_kind = owner or (created_by, "user")
        thread_uuid = uuid7()
        root_thread_id = None
        if parent_thread_id is not None:
            parent = (
                await self._session.execute(
                    select(
                        Thread.source_app,
                        Thread.memory,
                        Thread.root_thread_uuid,
                        Thread.workspace_dir,
                        Thread.owner_uuid,
                        Thread.owner_kind,
                        Thread.app_workspace_uuid,
                        Thread.scheduled_task_uuid,
                    ).where(Thread.thread_uuid == parent_thread_id)
                )
            ).one_or_none()
            root_thread_id = parent_thread_id
            if parent is not None:
                source_app, memory = parent.source_app, parent.memory
                root_thread_id = parent.root_thread_uuid or parent_thread_id
                workspace_dir = parent.workspace_dir
                owner_uuid, owner_kind = parent.owner_uuid, parent.owner_kind
                app_workspace = parent.app_workspace_uuid
                scheduled_task = parent.scheduled_task_uuid
        thread = Thread(
            thread_uuid=thread_uuid,
            agent_uuid=agent_id,
            title=title,
            title_source="manual" if title else "pending",
            status=status,
            created_by_uuid=created_by,
            parent_thread_uuid=parent_thread_id,
            root_thread_uuid=root_thread_id,
            subagent_name=subagent_name,
            source_app=source_app,
            memory=memory,
            workspace_dir=workspace_dir or DEFAULT_WORKSPACE_DIR,
            owner_uuid=owner_uuid,
            owner_kind=owner_kind,
            app_workspace_uuid=app_workspace,
            platform_services=list(platform_services) or None,
            scheduled_task_uuid=scheduled_task,
        )
        self._session.add(thread)
        await self._session.flush()
        await self._session.refresh(thread)
        return thread

    async def archive_of_agent(self, agent_id: UUID) -> int:
        stmt = (
            update(Thread)
            .where(Thread.agent_uuid == agent_id, Thread.status != "archived")
            .values(status="archived")
        )
        return affected(await self._session.execute(stmt))

    async def find_subagent(self, parent_thread_id: UUID, name: str) -> Thread | None:
        stmt = select(Thread).where(
            Thread.parent_thread_uuid == parent_thread_id,
            Thread.subagent_name == name,
            Thread.status == "active",
        )
        return (await self._session.execute(stmt)).scalars().one_or_none()

    async def archive_subagent(self, thread: Thread) -> None:
        thread.status = "archived"
        await self._session.flush()

    async def count_subagent_threads(self, parent_thread_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Thread)
            .where(Thread.parent_thread_uuid == parent_thread_id)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def add_message(
        self,
        *,
        thread_id: UUID,
        role: str,
        content: builtins.list[dict],
        run_id: UUID | None = None,
        kind: str = KIND_CHAT,
    ) -> Message:
        message = Message(
            thread_uuid=thread_id, role=role, content=content, run_uuid=run_id, kind=kind
        )
        self._session.add(message)
        await self._session.flush()
        await self._session.refresh(message)
        return message

    async def add_messages(
        self,
        *,
        thread_id: UUID,
        messages: Sequence[StoredMessage],
        run_id: UUID | None = None,
    ) -> int:
        if not messages:
            return 0
        base = datetime.now(UTC)
        self._session.add_all(
            [
                Message(
                    thread_uuid=thread_id,
                    role=stored.role,
                    kind=stored.kind,
                    content=stored.content,
                    run_uuid=run_id,
                    created_at=base + timedelta(microseconds=index),
                )
                for index, stored in enumerate(messages)
            ]
        )
        await self._session.flush()
        return len(messages)

    async def set_generated_title(self, thread_id: UUID, *, title: str, degraded: bool) -> bool:
        stmt = (
            update(Thread)
            .where(Thread.thread_uuid == thread_id, Thread.title_source != "manual")
            .values(title=title, title_source="fallback" if degraded else "generated")
        )
        result = await self._session.execute(stmt)
        return bool(affected(result))

    async def set_placeholder_title(self, thread_id: UUID, *, title: str) -> bool:
        stmt = (
            update(Thread)
            .where(
                Thread.thread_uuid == thread_id,
                Thread.title_source == "pending",
                Thread.title == "",
            )
            .values(title=title)
        )
        result = await self._session.execute(stmt)
        return bool(affected(result))

    async def count_messages(self, thread_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Message)
            .where(Message.thread_uuid == thread_id, Message.kind == KIND_CHAT)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def tree_ids(self, thread: Thread) -> builtins.list[UUID]:
        ids = [thread.thread_uuid]
        frontier = [thread.thread_uuid]
        while frontier:
            frontier = list(
                await self._session.scalars(
                    select(Thread.thread_uuid).where(Thread.parent_thread_uuid.in_(frontier))
                )
            )
            ids.extend(frontier)
        return ids

    async def unfinished_runs(self, ids: Sequence[UUID]) -> builtins.list[tuple[UUID, str]]:
        rows = await self._session.execute(
            select(Run.run_uuid, Run.status).where(
                Run.thread_uuid.in_(ids), Run.status.in_(("queued", "running", "suspended"))
            )
        )
        return [(run_id, status) for run_id, status in rows]

    async def delete(self, thread: Thread) -> None:
        from ..db.models import (
            Approval,
            CliSession,
            MemoryBackfill,
            Message,
            MessageFeedback,
            Run,
            RunEvent,
            RunState,
            SandboxExecution,
            ThreadContext,
            ThreadMemory,
        )

        ids = await self.tree_ids(thread)
        run_ids = select(Run.run_uuid).where(Run.thread_uuid.in_(ids)).scalar_subquery()
        for stmt in (
            delete(Approval).where(Approval.run_uuid.in_(run_ids)),
            delete(RunState).where(RunState.run_uuid.in_(run_ids)),
            delete(SandboxExecution).where(SandboxExecution.run_uuid.in_(run_ids)),
            delete(RunEvent).where(RunEvent.thread_uuid.in_(ids)),
            delete(MessageFeedback).where(MessageFeedback.thread_uuid.in_(ids)),
            delete(Message).where(Message.thread_uuid.in_(ids)),
            delete(Run).where(Run.thread_uuid.in_(ids)),
            delete(ThreadContext).where(ThreadContext.thread_uuid.in_(ids)),
            delete(CliSession).where(CliSession.thread_uuid.in_(ids)),
            delete(ThreadMemory).where(ThreadMemory.thread_uuid.in_(ids)),
            delete(MemoryBackfill).where(MemoryBackfill.thread_uuid.in_(ids)),
            delete(Thread).where(Thread.thread_uuid.in_(ids[1:])),
        ):
            await self._session.execute(stmt)
        await self._session.delete(thread)
        await self._session.flush()
