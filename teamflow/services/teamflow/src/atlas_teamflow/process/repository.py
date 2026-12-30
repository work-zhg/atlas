from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import case, func, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, NotFound
from ..i18n import t
from ..projects.models import ProjectRole, TemplateBinding
from .models import Process, ProcessEvent, ProcessNode, ReviewRound, Submission, Vote
from .status import NodeStatus, ProcessStatus, ReviewStatus

__all__ = ["NO_BASE", "ProcessRepository"]

NO_BASE = 1000


class AgentStats(TypedDict):
    """一个数字员工在团队里：正在做的节点、完成的节点、平均几轮通过。"""

    working: int
    passed: int
    avg_rounds: float | None


class ProcessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, *rows: ProcessNode | Submission | ReviewRound | Vote) -> None:
        self._session.add_all(rows)

    async def flush(self) -> None:
        await self._session.flush()

    async def get(self, process_uuid: UUID, *, lock: bool = False) -> Process:
        stmt = select(Process).where(Process.uuid == process_uuid)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        proc = await self._session.scalar(stmt)
        if proc is None:
            raise NotFound("PROCESS_NOT_FOUND", t("flow.missing"))
        return proc

    async def from_thread(
        self, thread: str, project_uuid: UUID, template_uuid: UUID, title: str
    ) -> Process | None:
        return await self._session.scalar(
            select(Process)
            .where(
                Process.project_uuid == project_uuid,
                Process.template_uuid == template_uuid,
                Process.title == title,
                Process.source_thread == thread,
            )
            .order_by(Process.id)
            .limit(1)
        )

    async def insert_numbered(self, proc: Process) -> None:
        for _ in range(8):
            proc.no = await self.next_no()
            try:
                async with self._session.begin_nested():
                    self._session.add(proc)
                    await self._session.flush()
                return
            except IntegrityError:
                continue
        raise Conflict("PROCESS_NO_BUSY", t("flow.tooManyStarting"))

    async def next_no(self) -> int:
        top = await self._session.scalar(select(func.max(Process.no)))
        return int(top or NO_BASE) + 1

    async def nodes_of(self, process_uuids: Collection[UUID]) -> dict[UUID, list[ProcessNode]]:
        out: dict[UUID, list[ProcessNode]] = {u: [] for u in process_uuids}
        if out:
            for n in await self._session.scalars(
                select(ProcessNode)
                .where(ProcessNode.process_uuid.in_(process_uuids))
                .order_by(ProcessNode.id)
            ):
                out[n.process_uuid].append(n)
        return out

    async def nodes(self, proc: Process) -> dict[str, ProcessNode]:
        return {n.node_id: n for n in (await self.nodes_of([proc.uuid]))[proc.uuid]}

    async def node(self, proc: Process, node_id: str) -> ProcessNode:
        n = await self._session.scalar(
            select(ProcessNode).where(
                ProcessNode.process_uuid == proc.uuid, ProcessNode.node_id == node_id
            )
        )
        if n is None:
            raise NotFound("NODE_NOT_FOUND", t("step.missing"))
        return n

    async def node_by_uuid(self, node_uuid: UUID) -> tuple[Process, ProcessNode]:
        n = await self._session.scalar(select(ProcessNode).where(ProcessNode.uuid == node_uuid))
        if n is None:
            raise NotFound("NODE_NOT_FOUND", t("step.missing"))
        return await self.get(n.process_uuid), n

    async def page(
        self,
        project_uuid: UUID,
        *,
        uid: UUID,
        waiting: Collection[UUID] = (),
        status: str | None = None,
        q: str | None = None,
        template_uuid: UUID | None = None,
        mine: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Process], int]:
        stmt = select(Process).where(Process.project_uuid == project_uuid)
        if status:
            stmt = stmt.where(Process.status == status)
        if q and q.strip():
            stmt = stmt.where(Process.title.icontains(q.strip(), autoescape=True))
        if template_uuid:
            stmt = stmt.where(Process.template_uuid == template_uuid)
        if mine:
            executes = (
                select(ProcessNode.id)
                .join(ProjectRole, ProjectRole.role_key == ProcessNode.exec_role)
                .join(TemplateBinding, TemplateBinding.uuid == ProjectRole.binding_uuid)
                .where(
                    ProcessNode.process_uuid == Process.uuid,
                    TemplateBinding.project_uuid == Process.project_uuid,
                    TemplateBinding.template_uuid == Process.template_uuid,
                    ProjectRole.assignee_type == "user",
                    ProjectRole.assignee_uuid == uid,
                )
                .exists()
            )
            stmt = stmt.where(or_(Process.started_by == uid, Process.uuid.in_(waiting), executes))
        total = await self._session.scalar(select(func.count()).select_from(stmt.subquery()))
        order: list[Any] = [Process.no.desc()]
        if waiting:
            order.insert(0, case((Process.uuid.in_(waiting), 0), else_=1))
        rows = await self._session.scalars(stmt.order_by(*order).limit(limit).offset(offset))
        return list(rows), int(total or 0)

    async def running_counts(self, project_uuids: Collection[UUID]) -> dict[UUID, dict[UUID, int]]:
        out: dict[UUID, dict[UUID, int]] = {u: {} for u in project_uuids}
        if out:
            rows = await self._session.execute(
                select(Process.project_uuid, Process.template_uuid, func.count())
                .where(
                    Process.project_uuid.in_(project_uuids),
                    Process.status == ProcessStatus.RUNNING,
                )
                .group_by(Process.project_uuid, Process.template_uuid)
            )
            for project, template, n in rows:
                out[project][template] = int(n)
        return out

    async def agent_stats(self, team_uuid: UUID) -> dict[str, AgentStats]:
        rows = (
            await self._session.execute(
                select(ProcessNode.atlas_agent_id, ProcessNode.status, ProcessNode.round)
                .join(Process, Process.uuid == ProcessNode.process_uuid)
                .where(Process.team_uuid == team_uuid, ProcessNode.atlas_agent_id.is_not(None))
            )
        ).all()
        working: Counter[str] = Counter()
        rounds: dict[str, list[int]] = {}
        for agent, status, rnd in rows:
            passed = rounds.setdefault(agent, [])
            if status in (NodeStatus.WORKING, NodeStatus.EXIT_REVIEW):
                working[agent] += 1
            elif status in (NodeStatus.PASSED, NodeStatus.EXITED):
                passed.append(rnd)
        return {
            agent: {
                "working": working[agent],
                "passed": len(passed),
                "avg_rounds": round(sum(passed) / len(passed), 1) if passed else None,
            }
            for agent, passed in rounds.items()
        }

    async def submissions(self, n: ProcessNode) -> list[Submission]:
        return list(
            await self._session.scalars(
                select(Submission).where(Submission.node_uuid == n.uuid).order_by(Submission.round)
            )
        )

    async def submissions_by_uuid(self, uuids: list[UUID]) -> dict[UUID, Submission]:
        if not uuids:
            return {}
        rows = await self._session.scalars(select(Submission).where(Submission.uuid.in_(uuids)))
        return {x.uuid: x for x in rows}

    async def latest_submissions(self, node_uuids: Collection[UUID]) -> dict[UUID, Submission]:
        if not node_uuids:
            return {}
        rows = await self._session.scalars(
            select(Submission)
            .where(Submission.node_uuid.in_(node_uuids))
            .distinct(Submission.node_uuid)
            .order_by(Submission.node_uuid, Submission.round.desc())
        )
        return {x.node_uuid: x for x in rows}

    async def submission_of(self, n: ProcessNode) -> Submission | None:
        return await self._session.scalar(
            select(Submission).where(Submission.node_uuid == n.uuid, Submission.round == n.round)
        )

    async def open_reviews(self, node_uuids: Collection[UUID]) -> dict[UUID, ReviewRound]:
        if not node_uuids:
            return {}
        rows = await self._session.scalars(
            select(ReviewRound).where(
                ReviewRound.node_uuid.in_(node_uuids), ReviewRound.status == ReviewStatus.OPEN
            )
        )
        return {r.node_uuid: r for r in rows}

    async def open_review(self, n: ProcessNode) -> ReviewRound | None:
        return (await self.open_reviews([n.uuid])).get(n.uuid)

    async def reviews(self, n: ProcessNode) -> list[tuple[ReviewRound, list[Vote]]]:
        rounds = list(
            await self._session.scalars(
                select(ReviewRound).where(ReviewRound.node_uuid == n.uuid).order_by(ReviewRound.id)
            )
        )
        votes: dict[UUID, list[Vote]] = defaultdict(list)
        if rounds:
            for v in await self._session.scalars(
                select(Vote).where(Vote.review_uuid.in_([r.uuid for r in rounds])).order_by(Vote.id)
            ):
                votes[v.review_uuid].append(v)
        return [(r, votes[r.uuid]) for r in rounds]

    async def has_voted(self, rr: ReviewRound, uid: UUID) -> bool:
        found = await self._session.scalar(
            select(Vote.id).where(Vote.review_uuid == rr.uuid, Vote.reviewer == uid)
        )
        return found is not None

    async def approvals(self, rr: ReviewRound) -> int:
        n = await self._session.scalar(
            select(func.count())
            .select_from(Vote)
            .where(Vote.review_uuid == rr.uuid, Vote.decision == "approve")
        )
        return int(n or 0)

    @staticmethod
    def _waiting_for(uid: UUID, *what: Any) -> Any:
        voted = select(Vote.review_uuid).where(Vote.reviewer == uid)
        return (
            select(*what)
            .select_from(Process)
            .join(ProcessNode, ProcessNode.process_uuid == Process.uuid)
            .join(ReviewRound, ReviewRound.node_uuid == ProcessNode.uuid)
            .where(
                Process.status == ProcessStatus.RUNNING,
                ReviewRound.status == ReviewStatus.OPEN,
                type_coerce(ReviewRound.reviewers, JSONB).contains([str(uid)]),
                ReviewRound.uuid.not_in(voted),
            )
        )

    async def open_reviews_for(
        self, uid: UUID, *, project_uuid: UUID | None = None
    ) -> list[tuple[Process, ProcessNode, ReviewRound]]:
        stmt = self._waiting_for(uid, Process, ProcessNode, ReviewRound).order_by(ReviewRound.id)
        if project_uuid:
            stmt = stmt.where(Process.project_uuid == project_uuid)
        return [(p, n, r) for p, n, r in (await self._session.execute(stmt)).all()]

    async def waiting_counts(self, uid: UUID, project_uuids: Collection[UUID]) -> dict[UUID, int]:
        if not project_uuids:
            return {}
        rows = await self._session.execute(
            self._waiting_for(uid, Process.project_uuid, func.count())
            .where(Process.project_uuid.in_(project_uuids))
            .group_by(Process.project_uuid)
        )
        return {project: int(n) for project, n in rows}

    async def last_activity(self, process_uuids: list[UUID]) -> dict[UUID, datetime]:
        if not process_uuids:
            return {}
        rows = await self._session.execute(
            select(ProcessEvent.process_uuid, func.max(ProcessEvent.created_at))
            .where(ProcessEvent.process_uuid.in_(process_uuids))
            .group_by(ProcessEvent.process_uuid)
        )
        return {u: t for u, t in rows.all()}

    async def events(
        self,
        proc: Process,
        *,
        after: int = 0,
        node_id: str | None = None,
        types: list[str] | None = None,
        limit: int = 500,
    ) -> list[ProcessEvent]:
        stmt = select(ProcessEvent).where(
            ProcessEvent.process_uuid == proc.uuid, ProcessEvent.seq > after
        )
        if node_id:
            stmt = stmt.where(ProcessEvent.node_id == node_id)
        if types:
            stmt = stmt.where(ProcessEvent.type.in_(types))
        return list(await self._session.scalars(stmt.order_by(ProcessEvent.seq).limit(limit)))

    async def materials(self, proc: Process) -> list[str]:
        seen: dict[str, None] = {}
        for e in await self.events(proc, types=["space.uploaded"], limit=5000):
            path = e.data.get("path")
            if isinstance(path, str) and path:
                seen.setdefault(path, None)
        return list(seen)
