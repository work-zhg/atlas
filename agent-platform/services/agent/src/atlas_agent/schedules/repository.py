from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_engine.contracts.messages import KIND_CHAT
from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from ..db.models import (
    FIRE_OPEN,
    Agent,
    Approval,
    Device,
    Message,
    Run,
    ScheduledTask,
    TaskFire,
    ToldBefore,
)
from ..db.session import fetch_one
from ..repositories.device import DeviceRepository

__all__ = ["FireRow", "ScheduledTaskRepository", "TaskRow", "waits_of"]

_AGENT_BRIEF = (Agent.agent_uuid, Agent.name, Agent.avatar_key, Agent.status)
_NOT_RUN = ("failed", "not_started")


@dataclass(frozen=True)
class FireRow:
    fire: TaskFire
    run: Run | None
    said: str


@dataclass(frozen=True)
class TaskRow:
    task: ScheduledTask
    agent: Agent
    device: Device | None
    last: FireRow | None


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def waits_of(run_uuid: Any) -> Select[tuple[Approval]]:
    r = aliased(Run)
    return (
        select(Approval)
        .join(r, r.run_uuid == Approval.run_uuid)
        .where(
            or_(r.run_uuid == run_uuid, r.root_run_uuid == run_uuid),
            Approval.status == "pending",
        )
        .order_by(Approval.id)
    )


class ScheduledTaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(
        self, task_uuid: UUID, *, owner: UUID | None = None, lock: bool = False
    ) -> ScheduledTask | None:
        stmt = select(ScheduledTask).where(ScheduledTask.task_uuid == task_uuid)
        if owner is not None:
            stmt = stmt.where(ScheduledTask.user_uuid == owner)
        return await self._session.scalar(stmt.with_for_update() if lock else stmt)

    async def enabled_count(self, owner: UUID, *, but: UUID | None = None) -> int:
        stmt = select(func.count(ScheduledTask.id)).where(
            ScheduledTask.user_uuid == owner, ScheduledTask.enabled.is_(True)
        )
        if but is not None:
            stmt = stmt.where(ScheduledTask.task_uuid != but)
        return await self._session.scalar(stmt) or 0

    async def waiting_count(self, owner: UUID) -> int:
        mine = select(ScheduledTask.task_uuid).where(ScheduledTask.user_uuid == owner)
        stmt = select(func.count(TaskFire.id)).where(
            TaskFire.task_uuid.in_(mine), TaskFire.status == "waiting"
        )
        return await self._session.scalar(stmt) or 0

    async def folders_taken(self, owner: UUID, folders: Collection[str]) -> set[str]:
        return set(
            await self._session.scalars(
                select(ScheduledTask.workspace_dir).where(
                    ScheduledTask.user_uuid == owner,
                    ScheduledTask.workspace_dir.in_(list(folders)),
                )
            )
        )

    async def page_of(
        self, owner: UUID, *, state: str | None, q: str, page: int, size: int
    ) -> tuple[list[TaskRow], int]:
        where: list[Any] = [ScheduledTask.user_uuid == owner]
        if q.strip():
            where.append(ScheduledTask.name.ilike(_like(q.strip()), escape="\\"))
        match state:
            case "enabled":
                where.append(ScheduledTask.enabled.is_(True))
            case "paused":
                where.append(ScheduledTask.enabled.is_(False))
            case "attention":
                where.append(self._needs_attention())
        total = await self._session.scalar(select(func.count(ScheduledTask.id)).where(*where))
        rows = (
            await self._session.scalars(
                select(ScheduledTask)
                .where(*where)
                .order_by(ScheduledTask.id.desc())
                .limit(size)
                .offset((page - 1) * size)
            )
        ).all()
        return await self._filled(rows), total or 0

    @staticmethod
    def _needs_attention() -> Any:
        last, waiting = aliased(TaskFire), aliased(TaskFire)
        latest = (
            select(func.max(last.id))
            .where(last.task_uuid == ScheduledTask.task_uuid, last.status != "skipped")
            .scalar_subquery()
        )
        broken = aliased(TaskFire)
        return or_(
            exists().where(
                waiting.task_uuid == ScheduledTask.task_uuid, waiting.status == "waiting"
            ),
            exists().where(broken.id == latest, broken.status.in_(_NOT_RUN)),
            ScheduledTask.paused_because.in_(("agent_gone", "device_gone")),
        )

    async def row(self, task: ScheduledTask) -> TaskRow:
        return (await self._filled([task]))[0]

    async def _filled(self, tasks: Sequence[ScheduledTask]) -> list[TaskRow]:
        if not tasks:
            return []
        agents = {
            a.agent_uuid: a
            for a in await self._session.scalars(
                select(Agent)
                .options(load_only(*_AGENT_BRIEF, raiseload=True))
                .where(Agent.agent_uuid.in_({t.agent_uuid for t in tasks}))
            )
        }
        devices = await DeviceRepository(self._session).many(
            {t.device_uuid for t in tasks if t.device_uuid}
        )
        last = await self._last_of([t.task_uuid for t in tasks])
        return [
            TaskRow(
                t,
                agents[t.agent_uuid],
                devices.get(t.device_uuid) if t.device_uuid else None,
                last.get(t.task_uuid),
            )
            for t in tasks
        ]

    async def _last_of(self, tasks: Sequence[UUID]) -> Mapping[UUID | None, FireRow]:
        among = TaskFire.task_uuid.in_(tasks)
        latest = select(func.max(TaskFire.id)).where(among).group_by(TaskFire.task_uuid)
        found = await self._session.scalars(
            select(TaskFire)
            .where(or_(TaskFire.id.in_(latest), and_(among, TaskFire.status.in_(FIRE_OPEN))))
            .order_by(TaskFire.id)
        )
        last: dict[UUID | None, TaskFire] = {}
        for fire in found:
            before = last.get(fire.task_uuid)
            if before is None or not before.is_open:
                last[fire.task_uuid] = fire
        rows = await self._with_runs(list(last.values()))
        return {row.fire.task_uuid: row for row in rows}

    async def fire(self, fire_uuid: UUID, owner: UUID) -> FireRow | None:
        fire = await fetch_one(
            self._session, TaskFire, TaskFire.fire_uuid == fire_uuid, TaskFire.user_uuid == owner
        )
        return (await self._with_runs([fire]))[0] if fire is not None else None

    async def fires_of(
        self, task_uuid: UUID, *, show: str | None, page: int, size: int
    ) -> tuple[list[FireRow], int]:
        where: list[Any] = [TaskFire.task_uuid == task_uuid]
        match show:
            case "notified":
                where.append(TaskFire.notified > 0)
            case "attention":
                where.append(TaskFire.status.in_(("waiting", "skipped", *_NOT_RUN)))
        total = await self._session.scalar(select(func.count(TaskFire.id)).where(*where))
        rows = (
            await self._session.scalars(
                select(TaskFire)
                .where(*where)
                .order_by(TaskFire.id.desc())
                .limit(size)
                .offset((page - 1) * size)
            )
        ).all()
        return await self._with_runs(rows), total or 0

    async def _with_runs(self, fires: Sequence[TaskFire]) -> list[FireRow]:
        ids = [f.run_uuid for f in fires if f.run_uuid is not None]
        if not ids:
            return [FireRow(f, None, "") for f in fires]
        runs = {
            r.run_uuid: r
            for r in await self._session.scalars(select(Run).where(Run.run_uuid.in_(ids)))
        }
        said = await self.last_words(ids)
        return [
            FireRow(
                f,
                runs.get(f.run_uuid) if f.run_uuid else None,
                said.get(f.run_uuid, "") if f.run_uuid else "",
            )
            for f in fires
        ]

    async def last_words(self, runs: Sequence[UUID]) -> dict[UUID, str]:
        latest = (
            select(func.max(Message.id))
            .where(
                Message.run_uuid.in_(runs), Message.role == "assistant", Message.kind == KIND_CHAT
            )
            .group_by(Message.run_uuid)
        )
        rows = await self._session.execute(
            select(Message.run_uuid, Message.content).where(Message.id.in_(latest))
        )
        return {
            run: "\n\n".join(
                str(b["text"]) for b in content or [] if b.get("type") == "text" and b.get("text")
            ).strip()
            for run, content in rows
            if run is not None
        }

    async def open_fire(self, task_uuid: UUID) -> TaskFire | None:
        return await fetch_one(
            self._session,
            TaskFire,
            TaskFire.task_uuid == task_uuid,
            TaskFire.status.in_(FIRE_OPEN),
        )

    async def delete(self, task: ScheduledTask) -> None:
        key = task.task_uuid
        await self._session.execute(delete(TaskFire).where(TaskFire.task_uuid == key))
        await self._session.execute(delete(ToldBefore).where(ToldBefore.task_uuid == key))
        await self._session.delete(task)
        await self._session.flush()
