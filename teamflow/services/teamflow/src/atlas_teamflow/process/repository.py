"""ProcessRepository：读写流程运行的六张表。

★ 节点、提交、评审按一批节点一次查（…s_of 这类方法），列流程、看详情、推进时都不逐个节点查库。
"""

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
from ..projects.models import ProjectRole, TemplateBinding
from .models import Process, ProcessEvent, ProcessNode, ReviewRound, Submission, Vote
from .status import NodeStatus, ProcessStatus, ReviewStatus

__all__ = ["NO_BASE", "ProcessRepository"]

#: 流程编号从这里往上数，显示成 F-1001、F-1002…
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

    # ───────────────────────────── 流程和节点

    async def get(self, process_uuid: UUID, *, lock: bool = False) -> Process:
        stmt = select(Process).where(Process.uuid == process_uuid)
        if lock:
            # ★ 锁外先读过的话，会话里缓存着旧值（事件序号、表单值）：锁到行之后要按库里的刷新，
            #   否则锁外读和上锁之间别的事务写了事件，这里会拿旧的序号接着写
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        proc = await self._session.scalar(stmt)
        if proc is None:
            raise NotFound("PROCESS_NOT_FOUND", "流程不存在")
        return proc

    async def insert_numbered(self, proc: Process) -> None:
        """编号 = 租户内最大 + 1；并发撞唯一约束就重取。"""
        for _ in range(8):
            proc.no = await self.next_no()
            try:
                async with self._session.begin_nested():
                    self._session.add(proc)
                    await self._session.flush()
                return
            except IntegrityError:
                continue
        raise Conflict("PROCESS_NO_BUSY", "同时发起的流程太多，请重试")

    async def next_no(self) -> int:
        top = await self._session.scalar(select(func.max(Process.no)))
        return int(top or NO_BASE) + 1

    async def nodes_of(self, process_uuids: Collection[UUID]) -> dict[UUID, list[ProcessNode]]:
        """{流程: 它的节点（按建的先后，就是模板里的顺序）}。"""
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
            raise NotFound("NODE_NOT_FOUND", "节点不存在")
        return n

    async def node_by_uuid(self, node_uuid: UUID) -> tuple[Process, ProcessNode]:
        n = await self._session.scalar(select(ProcessNode).where(ProcessNode.uuid == node_uuid))
        if n is None:
            raise NotFound("NODE_NOT_FOUND", "节点不存在")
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
        """项目的一页流程和总数。waiting = 等 uid 评审的流程，排最前；其余按编号倒序。

        mine：只要和 uid 有关的 —— 他发起的、等他评审的、他担任某一步执行角色的。
        """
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
        """{项目: {模板: 进行中的流程数}}；没有进行中的不在里面。"""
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
        """按数字员工汇总：正在做的节点数、完成的节点数、平均几轮通过。"""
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

    # ───────────────────────────── 提交和评审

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
        """{节点: 最近一次提交}；还没提交过的不在里面。"""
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
        """节点当前这一轮的提交。"""
        return await self._session.scalar(
            select(Submission).where(Submission.node_uuid == n.uuid, Submission.round == n.round)
        )

    async def open_reviews(self, node_uuids: Collection[UUID]) -> dict[UUID, ReviewRound]:
        """{节点: 进行中的评审}；不在评审中的不在里面。"""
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
        """我在名单里、还没表态的评审，连着它的节点、流程。"""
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
        """等我评审的（给「等你处理」）。不分页：只有还没表态的，处理完就不在了。"""
        stmt = self._waiting_for(uid, Process, ProcessNode, ReviewRound).order_by(ReviewRound.id)
        if project_uuid:
            stmt = stmt.where(Process.project_uuid == project_uuid)
        return [(p, n, r) for p, n, r in (await self._session.execute(stmt)).all()]

    async def waiting_counts(self, uid: UUID, project_uuids: Collection[UUID]) -> dict[UUID, int]:
        """{项目: 有几个评审等我}；没有的不在里面。"""
        if not project_uuids:
            return {}
        rows = await self._session.execute(
            self._waiting_for(uid, Process.project_uuid, func.count())
            .where(Process.project_uuid.in_(project_uuids))
            .group_by(Process.project_uuid)
        )
        return {project: int(n) for project, n in rows}

    # ───────────────────────────── 事件

    async def last_activity(self, process_uuids: list[UUID]) -> dict[UUID, datetime]:
        """每条流程最近一条事件的时间（流程列表的「更新」）。"""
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
        """成员上传过的文件（按上传先后，去重）。"""
        seen: dict[str, None] = {}
        for e in await self.events(proc, types=["space.uploaded"], limit=5000):
            path = e.data.get("path")
            if isinstance(path, str) and path:
                seen.setdefault(path, None)
        return list(seen)
