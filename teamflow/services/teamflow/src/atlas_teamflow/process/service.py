"""ProcessService：流程运行的唯一入口（c4-model/teamflow/code-process.html）。

节点七种状态：待开始 → 人机协同中 → 准出评审中 → 待下游准入 → 已通过；准入评审中、已打回。
准入是「下阶段准入」：上游准出后由下游的准入评审人审它交的东西，下游准入通过才开工；上游的全部
下游都开工了，上游才算通过；最后一个节点准出，流程完成。

★ 首节点（没有上游的节点）发起后停在待开始，等执行人往流程空间传好资料、点「开始」（begin）。
★ 改状态的方法都先锁流程行（SELECT … FOR UPDATE），同一条流程的推进串行。解析角色要问用户中心，
  在锁之前算好，锁里只用结果。
★ 三处锁定：发起锁模板版本；节点第一次开工锁数字员工；进评审锁评审人名单。执行人不锁，按项目
  当前分配。
★ 节点开工、冻结、停下只经 NodeWork 说「要做什么」，节点协作在提交后才调 Agent 平台。
★ 没有超时：协同和评审可能持续几天。
★ 流程表单的值存在流程行上（form_values），按锁定版本的表单定义解释；必填、可改都是表单规则
  （structure/form.py），这里只在发起、提交评审、改表单时组装表单事件交给规则查。改表单也锁流程行：
  「交过的必填字段不能清空」要看节点状态，两边在同一把锁里判断。
★ 节点、提交、评审按一批节点一次查（…s_of 这类方法），列流程、看详情、推进时都不逐个节点查库。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_notices import Notices
from sqlalchemy import case, func, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import structure
from ..audit import record
from ..db.types import utcnow
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..notices import PROCESS_CHANGED
from ..projects.models import ProjectRole, ProjectTemplate
from ..projects.service import ProjectService, RoleTable
from ..space.service import FlowSpaces, SpacePath
from ..structure.form import START, FormEvent, FormSpec, Stage, Violation, empty
from ..templates.service import TemplateService
from .models import Process, ProcessEvent, ProcessNode, ReviewRound, Submission, Vote
from .port import NodeWork, WorkOrder
from .status import STARTED, NodeStatus, ProcessStatus, ReviewStatus, move_node

__all__ = ["NO_BASE", "FormView", "NodeContext", "People", "ProcessService"]

#: 流程编号从这里往上数，显示成 F-1001、F-1002…
NO_BASE = 1000
#: 节点状态 → 表单规则里的阶段进度：交过 = 准出评审中、待下游准入、已通过
_PROGRESS = {
    NodeStatus.WORKING: "active",
    NodeStatus.EXIT_REVIEW: "submitted",
    NodeStatus.EXITED: "submitted",
    NodeStatus.PASSED: "submitted",
}


@dataclass
class People:
    """团队里能选的人：成员字段按账号换用户 id，记录和开工指令里按用户 id 写名字。"""

    by_account: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    accounts: dict[str, str] = field(default_factory=dict)


@dataclass
class FormView:
    """读表单、改表单的返回：定义、值（存的、接口写法、给人看的）、进行中的节点还缺什么、
    哪些字段交过不能清空；带了阶段就再给这个阶段要填和能改的字段。"""

    spec: FormSpec
    values: dict[str, Any]
    people: People
    missing: dict[str, list[str]]
    locked: dict[str, str]
    stage: Stage | None = None

    def json(self) -> dict[str, Any]:
        def one(f: dict[str, Any]) -> dict[str, Any]:
            v = self.values.get(f["key"])
            return {
                **f,
                "value": v,
                "input": self.spec.input_value(f, v, self.people.accounts),
                "text": None if empty(v) else self.spec.text(f, v, self.people.names),
            }

        out: dict[str, Any] = {
            "fields": [one(f) for f in self.spec.fields],
            "rules": [
                {"type": r.type, **r.stage.json(), "fields": list(r.fields)}
                for r in self.spec.rules
            ],
            "missing": self.missing,
            "locked": self.locked,
            "stage": None,
        }
        if self.stage is not None:
            editable = self.spec.editable_at(self.stage)
            out["stage"] = {
                **self.stage.json(),
                "required": [f["key"] for f in self.spec.required_at(self.stage)],
                "editable": None if editable is None else [f["key"] for f in editable],
            }
        return out


def _text(value: str | None, label: str, max_len: int) -> str:
    v = (value or "").strip()
    if not v:
        raise Invalid("VALIDATION_FAILED", f"请填写{label}")
    if len(v) > max_len:
        raise Invalid("VALIDATION_FAILED", f"{label}最多 {max_len} 个字符")
    return v


class NodeContext:
    """节点协作要的节点上下文：流程、空间、发起人、节点名、执行的数字员工。"""

    def __init__(self, proc: Process, node: ProcessNode) -> None:
        self.process_uuid = proc.uuid
        self.process_no = proc.no
        self.process_title = proc.title
        self.process_status = proc.status
        self.space_uuid = proc.space_uuid
        self.started_by = proc.started_by
        self.node_uuid = node.uuid
        self.node_id = node.node_id
        self.node_name = node.name
        self.node_status = node.status
        self.exec_role = node.exec_role
        self.atlas_agent_id = node.atlas_agent_id
        self.agent_uid = node.agent_uid


class ProcessService:
    def __init__(
        self,
        session: AsyncSession,
        projects: ProjectService,
        templates: TemplateService,
        spaces: FlowSpaces,
        notices: Notices,
        work: NodeWork | None = None,
    ) -> None:
        self.session = session
        self.notices = notices
        self.projects = projects
        self.templates = templates
        self.spaces = spaces
        #: 节点协作在组装时放进来（它也依赖流程运行，见 api/deps.py）
        self.work: NodeWork = work  # type: ignore[assignment]
        #: 团队里能选的人（按团队），锁外取好、锁里只用（一个请求一个服务实例）
        self._people: dict[UUID, People] = {}

    # ───────────────────────────── 读取

    async def get(self, process_uuid: UUID, *, lock: bool = False) -> Process:
        stmt = select(Process).where(Process.uuid == process_uuid)
        if lock:
            # ★ 锁外先读过的话，会话里缓存着旧值（事件序号、表单值）：锁到行之后要按库里的刷新，
            #   否则锁外读和上锁之间别的事务写了事件，这里会拿旧的序号接着写
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        proc = await self.session.scalar(stmt)
        if proc is None:
            raise NotFound("PROCESS_NOT_FOUND", "流程不存在")
        return proc

    async def structure_of(self, proc: Process) -> dict[str, Any]:
        return (await self.templates.version(proc.template_version_uuid)).structure

    async def nodes_of(self, process_uuids: Collection[UUID]) -> dict[UUID, list[ProcessNode]]:
        """{流程: 它的节点（按建的先后，就是模板里的顺序）}。"""
        out: dict[UUID, list[ProcessNode]] = {u: [] for u in process_uuids}
        if out:
            for n in await self.session.scalars(
                select(ProcessNode)
                .where(ProcessNode.process_uuid.in_(process_uuids))
                .order_by(ProcessNode.id)
            ):
                out[n.process_uuid].append(n)
        return out

    async def nodes(self, proc: Process) -> dict[str, ProcessNode]:
        return {n.node_id: n for n in (await self.nodes_of([proc.uuid]))[proc.uuid]}

    async def node(self, proc: Process, node_id: str) -> ProcessNode:
        n = await self.session.scalar(
            select(ProcessNode).where(
                ProcessNode.process_uuid == proc.uuid, ProcessNode.node_id == node_id
            )
        )
        if n is None:
            raise NotFound("NODE_NOT_FOUND", "节点不存在")
        return n

    async def node_by_uuid(self, node_uuid: UUID) -> tuple[Process, ProcessNode]:
        n = await self.session.scalar(select(ProcessNode).where(ProcessNode.uuid == node_uuid))
        if n is None:
            raise NotFound("NODE_NOT_FOUND", "节点不存在")
        return await self.get(n.process_uuid), n

    async def roles(self, proc: Process) -> RoleTable:
        """现在谁是这条流程的各个角色（按锁定版本的角色表、项目当前的分配）。会问用户中心：锁外调。

        已结束的流程，模板可能已经从项目解绑了：各角色当作没人担任，列表、详情照常能看。
        """
        return (await self.roles_of(proc.project_uuid, [proc]))[proc.template_version_uuid]

    async def roles_of(self, project_uuid: UUID, procs: Sequence[Process]) -> dict[UUID, RoleTable]:
        """一个项目里几条流程的角色：{锁定的模板版本: 角色表}。用户中心只问一次。"""
        template_of = {p.template_version_uuid: p.template_uuid for p in procs}
        versions = await self.templates.versions_by_uuid(template_of)
        return await self.projects.resolve_many(
            project_uuid, {v: (template_of[v], row.structure) for v, row in versions.items()}
        )

    async def executors(self, proc: Process, node: ProcessNode) -> list[UUID]:
        return (await self.roles(proc)).members.get(node.exec_role, [])

    def _require_running(self, proc: Process) -> None:
        if proc.status != ProcessStatus.RUNNING:
            raise Conflict("PROCESS_NOT_RUNNING", "流程已结束")

    @staticmethod
    def _require_executor(table: RoleTable, node: ProcessNode, actor: UUID) -> None:
        if actor not in table.members.get(node.exec_role, []):
            raise Forbidden("NOT_EXECUTOR", "只有这个节点的执行人可以做这件事")

    # ───────────────────────────── 事件

    def emit(
        self,
        proc: Process,
        type_: str,
        node_id: str | None = None,
        *,
        actor: UUID | None = None,
        **data: Any,
    ) -> None:
        proc.event_seq += 1
        self.session.add(
            ProcessEvent(
                process_uuid=proc.uuid,
                seq=proc.event_seq,
                type=type_,
                node_id=node_id,
                actor=actor,
                data=_jsonable(data),
            )
        )
        self.notices.after_commit(self.session, PROCESS_CHANGED, proc.uuid)

    async def record(
        self,
        process_uuid: UUID,
        type_: str,
        node_id: str | None = None,
        *,
        actor: UUID | None = None,
        **data: Any,
    ) -> None:
        """别的领域（节点协作、入口的上传）记一条流程事件：锁流程行，和它们的写同一个事务。"""
        proc = await self.get(process_uuid, lock=True)
        self.emit(proc, type_, node_id, actor=actor, **data)

    # ───────────────────────────── 发起

    async def start(
        self,
        project_uuid: UUID,
        template_uuid: UUID,
        title: str,
        *,
        actor: UUID,
        form: Mapping[str, Any] | None = None,
    ) -> Process:
        """配齐 → 查表单（发起事件）→ 授使用权 → 申请流程空间（锁外，空间登记会先提交）→
        一个事务里建流程和节点。表单不过就什么都不做。

        form 按字段名称传、值用给人看的写法。节点都停在待开始：首节点等执行人点「开始」。
        """
        title = _text(title, "流程标题", 100)
        project = await self.projects.get(project_uuid)
        ready = {b.template.uuid: b.version for b in await self.projects.launchable(project.uuid)}
        version = ready.get(template_uuid)
        if version is None:
            raise Conflict(
                "TEMPLATE_NOT_READY", "这个模板还没配齐角色，或者项目、团队已归档，不能发起"
            )
        values = await self._start_form(project.team_uuid, version.structure, form or {})
        await self.projects.grant_use(project.uuid, template_uuid, version.structure)
        space = await self.spaces.open(title=title, actor=actor)
        proc = Process(
            title=title,
            no=0,
            team_uuid=project.team_uuid,
            project_uuid=project.uuid,
            template_uuid=template_uuid,
            template_version_uuid=version.uuid,
            space_uuid=space.uuid,
            started_by=actor,
            form_values=values,
        )
        await self._insert_numbered(proc)
        for nid in structure.node_ids(version.structure):
            spec = version.structure["nodes"][nid]
            self.session.add(
                ProcessNode(
                    process_uuid=proc.uuid,
                    node_id=nid,
                    name=spec["name"],
                    exec_role=spec["exec_role"],
                )
            )
        await self.spaces.bind(space.uuid, proc.uuid)
        self.emit(
            proc,
            "process.started",
            actor=actor,
            title=title,
            version=version.version_no,
            form=len(values),
        )
        record(self.session, actor, "process.start", "process", proc.uuid, title)
        await self.session.flush()
        return proc

    async def _insert_numbered(self, proc: Process) -> None:
        """编号 = 租户内最大 + 1；并发撞唯一约束就重取。"""
        for _ in range(8):
            top = await self.session.scalar(select(func.max(Process.no)))
            proc.no = int(top or NO_BASE) + 1
            try:
                async with self.session.begin_nested():
                    self.session.add(proc)
                    await self.session.flush()
                return
            except IntegrityError:
                continue
        raise Conflict("PROCESS_NO_BUSY", "同时发起的流程太多，请重试")

    async def begin(self, process_uuid: UUID, node_id: str, *, actor: UUID) -> ProcessNode:
        """首节点由执行人点「开始」：这时才锁数字员工、排开工指令。"""
        pre = await self.get(process_uuid)
        table = await self.roles(pre)
        await self._prefetch_people(pre)
        proc = await self.get(process_uuid, lock=True)
        self._require_running(proc)
        s = await self.structure_of(proc)
        n = await self.node(proc, node_id)
        if node_id not in structure.roots(s):
            raise Conflict("NOT_ROOT_NODE", "只有第一个节点要手动开始，后面的节点按准入自动开工")
        if n.status != NodeStatus.PENDING:
            raise Conflict("NODE_ALREADY_STARTED", "这个节点已经开始了")
        self._require_executor(table, n, actor)
        await self._start_nodes(proc, [n], s, table, await self.nodes(proc), actor=actor)
        await self.session.flush()
        return n

    # ───────────────────────────── 推进

    async def _start_nodes(
        self,
        proc: Process,
        starting: Sequence[ProcessNode],
        s: dict[str, Any],
        table: RoleTable,
        nodes: dict[str, ProcessNode],
        *,
        feedback: str | None = None,
        actor: UUID | None = None,
    ) -> None:
        """这些节点开工，或进入下一轮（上游准出后，几条并行分支一起开工）。"""
        deps = structure.deps(s)
        ups = {nodes[u].uuid for n in starting for u in deps.get(n.node_id, [])}
        submitted = await self.latest_submissions(ups)
        materials = await self._materials(proc)
        orders: list[tuple[ProcessNode, WorkOrder]] = []
        for n in starting:
            move_node(n, NodeStatus.WORKING)
            n.round += 1
            if n.started_at is None:
                n.started_at = utcnow()
            if n.atlas_agent_id is None:
                agent = table.agents.get(n.exec_role)
                n.atlas_agent_id = agent[1] if agent else None
                n.agent_uid = agent[2] if agent else None
            upstream = [
                (nodes[u].name, list(sub.paths))
                for u in deps.get(n.node_id, [])
                if (sub := submitted.get(nodes[u].uuid)) is not None
            ]
            orders.append((n, self._work_order(proc, n, s, upstream, materials, feedback)))
            self.emit(
                proc,
                "node.started",
                n.node_id,
                actor=actor,
                round=n.round,
                agent=n.atlas_agent_id,
                to=_uids(table.members.get(n.exec_role, [])),
            )
        await self.work.kickoff(orders)

    def _work_order(
        self,
        proc: Process,
        n: ProcessNode,
        s: dict[str, Any],
        upstream: list[tuple[str, list[str]]],
        materials: list[str],
        feedback: str | None,
    ) -> WorkOrder:
        form = FormSpec(s.get("form"))
        stage = Stage.at(n.node_id)
        names = self._people.get(proc.team_uuid, People()).names
        values = proc.form_values or {}
        editable = form.editable_at(stage)
        return WorkOrder(
            node_name=n.name,
            instructions=s["nodes"][n.node_id].get("instructions") or "",
            round=n.round,
            title=proc.title,
            upstream=upstream,
            feedback=feedback,
            materials=materials,
            process_id=str(proc.uuid),
            form_filled=[
                (f["label"], form.text(f, values[f["key"]], names))
                for f in form.fields
                if not empty(values.get(f["key"]))
            ],
            form_missing=[
                f["label"] for f in form.required_at(stage) if empty(values.get(f["key"]))
            ],
            form_editable=None if editable is None else [f["label"] for f in editable],
        )

    async def _materials(self, proc: Process) -> list[str]:
        """成员上传过的文件（按上传先后，去重）。"""
        seen: dict[str, None] = {}
        for e in await self.events(proc, types=["space.uploaded"], limit=5000):
            path = e.data.get("path")
            if isinstance(path, str) and path:
                seen.setdefault(path, None)
        return list(seen)

    async def latest_submissions(self, node_uuids: Collection[UUID]) -> dict[UUID, Submission]:
        """{节点: 最近一次提交}；还没提交过的不在里面。"""
        if not node_uuids:
            return {}
        rows = await self.session.scalars(
            select(Submission)
            .where(Submission.node_uuid.in_(node_uuids))
            .distinct(Submission.node_uuid)
            .order_by(Submission.node_uuid, Submission.round.desc())
        )
        return {x.node_uuid: x for x in rows}

    async def _advance(self, proc: Process, s: dict[str, Any], table: RoleTable) -> None:
        """上游都准出（或已通过）的待开始 / 已打回节点：有准入就开准入评审，没有就开工。
        首节点没有上游，不在这里开。全部通过 → 流程完成。"""
        nodes = await self.nodes(proc)
        deps = structure.deps(s)
        starting: list[ProcessNode] = []
        admitting: list[ProcessNode] = []
        for nid, ups in deps.items():
            n = nodes[nid]
            if not ups or n.status not in (NodeStatus.PENDING, NodeStatus.RETURNED):
                continue
            if not all(nodes[u].status in (NodeStatus.EXITED, NodeStatus.PASSED) for u in ups):
                continue
            admit = s["nodes"][nid].get("admit")
            if admit and any(nodes[u].status == NodeStatus.EXITED for u in ups):
                admitting.append(n)
            else:
                starting.append(n)
        if starting:
            await self._start_nodes(proc, starting, s, table, nodes)
            for n in starting:
                self._settle_upstreams(proc, s, nodes, n.node_id)
        if admitting:
            ups_of = {n.node_id: [nodes[u].uuid for u in deps[n.node_id]] for n in admitting}
            submitted = await self.latest_submissions({u for us in ups_of.values() for u in us})
            for n in admitting:
                subs = [submitted[u] for u in ups_of[n.node_id] if u in submitted]
                self._open_review(proc, n, "admit", s["nodes"][n.node_id]["admit"], table, subs)
            await self.session.flush()
        if nodes and all(n.status == NodeStatus.PASSED for n in nodes.values()):
            proc.status, proc.finished_at = ProcessStatus.COMPLETED, utcnow()
            await self.spaces.seal(proc.space_uuid)
            self.emit(proc, "process.completed", to=[str(proc.started_by)])

    def _settle_upstreams(
        self, proc: Process, s: dict[str, Any], nodes: dict[str, ProcessNode], nid: str
    ) -> None:
        """nid 开工后：它的上游里「全部下游都已开工」的待下游准入节点 → 已通过。"""
        for u in structure.deps(s).get(nid, []):
            up = nodes[u]
            if up.status != NodeStatus.EXITED:
                continue
            if all(nodes[d].status in STARTED for d in structure.downstreams(s, u)):
                move_node(up, NodeStatus.PASSED)
                up.passed_at = utcnow()
                self.emit(proc, "node.passed", u)

    # ───────────────────────────── 评审

    async def open_reviews(self, node_uuids: Collection[UUID]) -> dict[UUID, ReviewRound]:
        """{节点: 进行中的评审}；不在评审中的不在里面。"""
        if not node_uuids:
            return {}
        rows = await self.session.scalars(
            select(ReviewRound).where(
                ReviewRound.node_uuid.in_(node_uuids), ReviewRound.status == ReviewStatus.OPEN
            )
        )
        return {r.node_uuid: r for r in rows}

    async def open_review(self, n: ProcessNode) -> ReviewRound | None:
        return (await self.open_reviews([n.uuid])).get(n.uuid)

    def _open_review(
        self,
        proc: Process,
        n: ProcessNode,
        stage: str,
        spec: dict[str, Any],
        table: RoleTable,
        submissions: Sequence[Submission],
    ) -> ReviewRound:
        """开一轮评审（调用方 flush）。submissions 是要审的提交：准出是本节点的，准入是上游的。"""
        reviewers: list[UUID] = []
        for role in spec.get("roles") or []:
            reviewers.extend(u for u in table.members.get(role, []) if u not in reviewers)
        rr = ReviewRound(
            node_uuid=n.uuid,
            stage=stage,
            # 准入发生在本节点开工之前：记为即将开始的那一轮
            round=n.round if stage == "exit" else n.round + 1,
            roles=list(spec.get("roles") or []),
            rule=spec.get("rule", "any"),
            reviewers=[str(u) for u in reviewers],
            submissions=[str(x.uuid) for x in submissions],
        )
        self.session.add(rr)
        move_node(n, NodeStatus.EXIT_REVIEW if stage == "exit" else NodeStatus.ADMIT_REVIEW)
        self.emit(
            proc,
            "review.opened",
            n.node_id,
            stage=stage,
            rule=rr.rule,
            reviewers=len(reviewers),
            to=_uids(reviewers),
        )
        return rr

    async def submit(
        self, process_uuid: UUID, node_id: str, paths: list[str], *, actor: UUID
    ) -> ReviewRound:
        """提交准出评审：从流程空间选文件（至少一个、都在），只记路径；锁评审人名单；冻结节点会话。

        评审人名单为空（角色没人）的评审可以重新提交，换成当前的名单。
        """
        clean = list(dict.fromkeys(SpacePath.of(p) for p in paths or []))
        if not clean:
            raise Invalid("NO_FILES", "至少选一个文件")
        pre = await self.get(process_uuid)
        missing = await self.spaces.exists(pre.space_uuid, clean)
        if missing:
            raise Invalid("FILES_MISSING", "这些文件不在流程空间里", missing=missing)
        table = await self.roles(pre)
        proc = await self.get(process_uuid, lock=True)
        self._require_running(proc)
        s = await self.structure_of(proc)
        n = await self.node(proc, node_id)
        self._require_executor(table, n, actor)
        spec = s["nodes"][n.node_id]["exit"]
        nodes = await self.nodes(proc)
        if n.status == NodeStatus.EXIT_REVIEW:
            rr = await self.open_review(n)
            if rr is None or rr.reviewers:
                raise Conflict("ALREADY_IN_REVIEW", "节点已经在评审中")
            rr.status, rr.closed_at = ReviewStatus.CANCELLED, utcnow()
        elif n.status != NodeStatus.WORKING:
            raise Conflict("NODE_NOT_WORKING", "节点不在人机协同中")
        values = proc.form_values or {}
        self._raise_violations(
            FormSpec(s.get("form")).check(
                self._form_event("submit", Stage.at(n.node_id), values, values, s, nodes)
            )
        )
        sub = await self.session.scalar(
            select(Submission).where(Submission.node_uuid == n.uuid, Submission.round == n.round)
        )
        if sub is None:
            sub = Submission(node_uuid=n.uuid, round=n.round, paths=clean, submitted_by=actor)
            self.session.add(sub)
        else:
            sub.paths, sub.submitted_by = clean, actor
        await self.session.flush()
        self.emit(proc, "submission.created", n.node_id, actor=actor, round=n.round, paths=clean)
        rr = self._open_review(proc, n, "exit", spec, table, [sub])
        await self.work.freeze(n)
        await self.session.flush()
        return rr

    async def vote(
        self,
        process_uuid: UUID,
        node_id: str,
        decision: str,
        comment: str | None,
        return_to: str | None,
        *,
        actor: UUID,
    ) -> ProcessNode:
        if decision not in ("approve", "reject"):
            raise Invalid("VALIDATION_FAILED", "decision 只能是 approve 或 reject")
        pre = await self.get(process_uuid)
        table = await self.roles(pre)
        await self._prefetch_people(pre)
        proc = await self.get(process_uuid, lock=True)
        self._require_running(proc)
        s = await self.structure_of(proc)
        n = await self.node(proc, node_id)
        rr = await self.open_review(n)
        if rr is None:
            raise Conflict("NO_OPEN_REVIEW", "节点不在评审中")
        if str(actor) not in rr.reviewers:
            raise Forbidden("NOT_REVIEWER", "你不在这一轮的评审名单里")
        if await self.session.scalar(
            select(Vote.id).where(Vote.review_uuid == rr.uuid, Vote.reviewer == actor)
        ):
            raise Conflict("ALREADY_VOTED", "你已经表过态了")
        deps = structure.deps(s)
        if decision == "reject":
            comment = _text(comment, "意见", 5000)
            if rr.stage == "admit" and not return_to:
                ups = deps.get(n.node_id, [])
                if len(ups) != 1:
                    raise Invalid("RETURN_TARGET_REQUIRED", "准入不通过要选打回到哪个上游节点")
                return_to = ups[0]
            if return_to and return_to not in structure.ancestors(s, n.node_id):
                raise Invalid("INVALID_RETURN_TARGET", "只能打回到本节点的上游节点")
        self.session.add(
            Vote(
                review_uuid=rr.uuid,
                reviewer=actor,
                decision=decision,
                comment=(comment or "").strip() or None,
                return_to=return_to if decision == "reject" else None,
            )
        )
        self.emit(
            proc,
            "vote.cast",
            n.node_id,
            actor=actor,
            stage=rr.stage,
            decision=decision,
            comment=(comment or "").strip()[:300] or None,
        )
        await self.session.flush()
        nodes = await self.nodes(proc)
        if decision == "reject":
            rr.status, rr.closed_at = ReviewStatus.REJECTED, utcnow()
            self.emit(
                proc,
                "review.rejected",
                n.node_id,
                actor=actor,
                stage=rr.stage,
                return_to=return_to,
                comment=(comment or "")[:300] or None,
            )
            if return_to:
                await self._send_back(
                    proc, s, table, nodes, n, return_to, comment or "", actor=actor
                )
            else:
                # 准出驳回：本节点下一轮，意见进工作单
                await self._start_nodes(proc, [n], s, table, nodes, feedback=comment, actor=actor)
            await self.session.flush()
            return n
        approvals = int(
            await self.session.scalar(
                select(func.count())
                .select_from(Vote)
                .where(Vote.review_uuid == rr.uuid, Vote.decision == "approve")
            )
            or 0
        )
        if rr.rule == "any" or approvals >= len(rr.reviewers):
            rr.status, rr.closed_at = ReviewStatus.APPROVED, utcnow()
            self.emit(proc, "review.approved", n.node_id, stage=rr.stage)
            if rr.stage == "admit":
                await self._start_nodes(proc, [n], s, table, nodes)
                self._settle_upstreams(proc, s, nodes, n.node_id)
            elif structure.downstreams(s, n.node_id):
                move_node(n, NodeStatus.EXITED)
                self.emit(proc, "node.exited", n.node_id)
            else:
                move_node(n, NodeStatus.PASSED)
                n.passed_at = utcnow()
                self.emit(proc, "node.passed", n.node_id)
            await self.session.flush()
            await self._advance(proc, s, table)
        await self.session.flush()
        return n

    async def _cancel_reviews(self, nodes: Collection[ProcessNode]) -> None:
        """取消这些节点进行中的评审。"""
        now = utcnow()
        for rr in (await self.open_reviews([n.uuid for n in nodes])).values():
            rr.status, rr.closed_at = ReviewStatus.CANCELLED, now

    async def _send_back(
        self,
        proc: Process,
        s: dict[str, Any],
        table: RoleTable,
        nodes: dict[str, ProcessNode],
        by: ProcessNode,
        target_id: str,
        comment: str,
        *,
        actor: UUID,
    ) -> None:
        """打回：目标回到人机协同中（下一轮，意见进工作单）；它已开工、在准入的后代 → 已打回，
        停下数字员工、取消进行中的评审。目标重新准出后，这些后代重新走准入。"""
        target = nodes[target_id]
        stopped: list[ProcessNode] = []
        after = [nodes[d] for d in structure.descendants(s, target_id)]
        await self._cancel_reviews(after)
        for d in after:
            if d.status == NodeStatus.PENDING:
                continue
            if d.started_at is not None:
                stopped.append(d)
            move_node(d, NodeStatus.RETURNED)
            d.passed_at = None
        if stopped:
            await self.work.stop(stopped)
        target.passed_at = None
        await self._start_nodes(proc, [target], s, table, nodes, feedback=comment, actor=actor)
        self.emit(
            proc,
            "node.returned",
            target_id,
            actor=actor,
            by=by.node_id,
            comment=comment[:500],
            to=_uids(table.members.get(target.exec_role, [])),
        )

    # ───────────────────────────── 流程表单

    async def people_of(self, team_uuid: UUID) -> People:
        """团队里能选的人（成员字段的候选人）。会问用户中心：锁外调，一个请求取一次。"""
        got = self._people.get(team_uuid)
        if got is None:
            got = People()
            for m in await self.projects.teams.members(team_uuid):
                uid = str(m.uid)
                got.names[uid] = m.name
                if m.account:
                    got.by_account[m.account.lower()] = uid
                    got.accounts[uid] = m.account
            self._people[team_uuid] = got
        return got

    async def _prefetch_people(self, proc: Process) -> None:
        """要开工的节点的工作单里写成员字段的名字：表单有成员字段才去取。"""
        form = FormSpec((await self.structure_of(proc)).get("form"))
        if any(f["type"] == "member" for f in form.fields):
            await self.people_of(proc.team_uuid)

    @staticmethod
    def _progress(nodes: Mapping[str, ProcessNode]) -> dict[Stage, Any]:
        out: dict[Stage, Any] = {START: "submitted"}
        for nid, n in nodes.items():
            out[Stage.at(nid)] = _PROGRESS.get(n.status, "pending")
        return out

    def _form_event(
        self,
        kind: Any,
        stage: Stage | None,
        before: Mapping[str, Any],
        after: Mapping[str, Any],
        s: dict[str, Any],
        nodes: Mapping[str, ProcessNode],
    ) -> FormEvent:
        names = {nid: spec.get("name") or nid for nid, spec in (s.get("nodes") or {}).items()}
        return FormEvent(kind, stage, before, after, self._progress(nodes), names)

    @staticmethod
    def _raise_violations(bad: list[Violation]) -> None:
        if bad:
            raise Invalid(
                "FORM_INVALID",
                "；".join(v.message for v in bad[:5]) + ("…" if len(bad) > 5 else ""),
                violations=[v.json() for v in bad],
            )

    async def _start_form(
        self, team_uuid: UUID, s: dict[str, Any], raw: Mapping[str, Any]
    ) -> dict[str, Any]:
        """发起时的表单：按名称换算 → 默认值（发起阶段能填的）→ 按发起事件查规则。"""
        form = FormSpec(s.get("form"))
        if not form.fields:
            return {}
        people = await self.people_of(team_uuid)
        values, bad = form.resolve(raw, people=people.by_account)
        bad += [
            Violation(f["label"], "value", f"「{f['label']}」发起后才能选：那时流程空间还是空的")
            for f in form.fields
            if f["type"] == "file" and not empty(values.get(f["key"]))
        ]
        editable = form.editable_at(START)
        allowed = None if editable is None else {f["key"] for f in editable}
        after = {
            **{k: v for k, v in form.defaults().items() if allowed is None or k in allowed},
            **values,
        }
        event = FormEvent("start", START, {}, after, {START: "active"}, {})
        self._raise_violations(bad + form.check(event))
        return {k: v for k, v in after.items() if not empty(v)}

    async def form(self, process_uuid: UUID, *, node_id: str | None = None) -> FormView:
        """读表单：定义（锁定的版本）、值、进行中的节点还缺什么、哪些交过不能清空；node 给了就再带
        这个阶段要填和能改的字段。"""
        proc = await self.get(process_uuid)
        s = await self.structure_of(proc)
        nodes = await self.nodes(proc)
        if node_id is not None and node_id not in nodes:
            raise NotFound("NODE_NOT_FOUND", "节点不存在")
        return self._view(
            proc,
            s,
            nodes,
            await self.people_of(proc.team_uuid),
            Stage.at(node_id) if node_id else None,
        )

    def _view(
        self,
        proc: Process,
        s: dict[str, Any],
        nodes: Mapping[str, ProcessNode],
        people: People,
        stage: Stage | None,
    ) -> FormView:
        form = FormSpec(s.get("form"))
        values = dict(proc.form_values or {})
        progress = self._progress(nodes)
        missing = {
            nid: [f["key"] for f in form.required_at(Stage.at(nid)) if empty(values.get(f["key"]))]
            for nid, n in nodes.items()
            if n.status == NodeStatus.WORKING
        }
        names = {nid: spec.get("name") or nid for nid, spec in (s.get("nodes") or {}).items()}
        locked: dict[str, str] = {}
        for rule in form.rules:
            if rule.type == "required" and progress.get(rule.stage) == "submitted":
                for key in rule.fields:
                    locked.setdefault(key, rule.stage.name(names))
        return FormView(
            form, values, people, {k: v for k, v in missing.items() if v}, locked, stage
        )

    async def update_form(
        self,
        process_uuid: UUID,
        changes: Mapping[str, Any],
        *,
        actor: UUID,
        node_id: str | None = None,
        agent: bool = False,
    ) -> FormView:
        """改表单：按名称传、只交改了的字段，按字段合并。

        node_id 给了 = 在这个阶段里改（人在步骤页、数字员工在它的节点里），按这个阶段的规则查；
        流程概览上改不带阶段。agent = 数字员工经 MCP 网关调：核对这个节点锁定的数字员工就是
        actor（会话号是调用方带来的，可能伪造），节点要在人机协同中（不在就不是这个阶段）。
        有一条违规整次不改；同一事务写一条 form.updated（改前改后）。
        """
        if not changes:
            raise Invalid("VALIDATION_FAILED", "没有要改的字段")
        pre = await self.get(process_uuid)
        s = await self.structure_of(pre)
        form = FormSpec(s.get("form"))
        people = await self.people_of(pre.team_uuid)
        values, bad = form.resolve(changes, people=people.by_account)
        files = [
            p
            for k, v in values.items()
            if (f := form.field(k)) and f["type"] == "file" and not empty(v)
            for p in (v if isinstance(v, list) else [v])
        ]
        if files:
            gone = await self.spaces.exists(pre.space_uuid, files)
            bad += [Violation(p, "value", f"流程空间里没有「{p}」") for p in gone]
        self._raise_violations(bad)
        if agent:
            if node_id is None:
                raise Forbidden("NOT_NODE_AGENT", "只能在节点的会话里改表单")
            await self._require_node_agent(pre, node_id, actor)
        proc = await self.get(process_uuid, lock=True)
        self._require_running(proc)
        nodes = await self.nodes(proc)
        stage: Stage | None = None
        if node_id is not None:
            if node_id not in nodes:
                raise NotFound("NODE_NOT_FOUND", "节点不存在")
            if agent and nodes[node_id].status != NodeStatus.WORKING:
                raise Conflict("NODE_NOT_WORKING", "这个节点不在人机协同中，现在不能改表单")
            stage = Stage.at(node_id)
        before = dict(proc.form_values or {})
        after = {**before, **values}
        self._raise_violations(form.check(self._form_event("edit", stage, before, after, s, nodes)))
        diff = []
        for key in values:
            f = form.field(key)
            if f is None or _same(before.get(key), after.get(key)):
                continue
            diff.append(
                {
                    "key": key,
                    "label": f["label"],
                    "before": form.text(f, before.get(key), people.names),
                    "after": form.text(f, after.get(key), people.names),
                }
            )
        if diff:
            proc.form_values = {k: v for k, v in after.items() if not empty(v)}
            self.emit(
                proc, "form.updated", node_id, actor=actor, changes=diff, by_agent=agent or None
            )
            await self.session.flush()
        return self._view(proc, s, nodes, people, stage)

    async def _require_node_agent(self, proc: Process, node_id: str, uid: UUID) -> None:
        n = await self.node(proc, node_id)
        locked = n.agent_uid
        if locked is None and n.atlas_agent_id:
            # 存量节点：锁定时还没记用户 id，按团队里的数字员工补上
            locked = await self.projects.teams.agent_uid(proc.team_uuid, n.atlas_agent_id)
            if locked is not None:
                n.agent_uid = locked
        if locked != uid:
            raise Forbidden("NOT_NODE_AGENT", "只有这个节点的数字员工能在它的会话里改表单")

    # ───────────────────────────── 终止

    async def terminate(
        self, process_uuid: UUID, reason: str | None, *, actor: UUID, is_owner: bool
    ) -> Process:
        """发起人或团队 Owner 可以终止：进行中的评审取消、数字员工停下、流程空间转只读。"""
        proc = await self.get(process_uuid, lock=True)
        self._require_running(proc)
        if proc.started_by != actor and not is_owner:
            raise Forbidden("TERMINATE_DENIED", "只有发起人或团队管理员能终止流程")
        proc.status, proc.finished_at = ProcessStatus.TERMINATED, utcnow()
        nodes = (await self.nodes(proc)).values()
        await self._cancel_reviews(nodes)
        started = [n for n in nodes if n.started_at is not None]
        if started:
            await self.work.stop(started)
        await self.spaces.seal(proc.space_uuid)
        self.emit(
            proc, "process.terminated", actor=actor, reason=(reason or "").strip()[:200] or None
        )
        record(self.session, actor, "process.terminate", "process", proc.uuid, proc.title)
        await self.session.flush()
        return proc

    # ───────────────────────────── 查询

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
                .join(ProjectTemplate, ProjectTemplate.uuid == ProjectRole.binding_uuid)
                .where(
                    ProcessNode.process_uuid == Process.uuid,
                    ProjectTemplate.project_uuid == Process.project_uuid,
                    ProjectTemplate.template_uuid == Process.template_uuid,
                    ProjectRole.assignee_type == "user",
                    ProjectRole.assignee_uuid == uid,
                )
                .exists()
            )
            stmt = stmt.where(or_(Process.started_by == uid, Process.uuid.in_(waiting), executes))
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        order: list[Any] = [Process.no.desc()]
        if waiting:
            order.insert(0, case((Process.uuid.in_(waiting), 0), else_=1))
        rows = await self.session.scalars(stmt.order_by(*order).limit(limit).offset(offset))
        return list(rows), int(total or 0)

    async def running_counts(self, project_uuids: Collection[UUID]) -> dict[UUID, dict[UUID, int]]:
        """{项目: {模板: 进行中的流程数}}；没有进行中的不在里面。"""
        out: dict[UUID, dict[UUID, int]] = {u: {} for u in project_uuids}
        if out:
            rows = await self.session.execute(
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

    async def submissions(self, n: ProcessNode) -> list[Submission]:
        return list(
            await self.session.scalars(
                select(Submission).where(Submission.node_uuid == n.uuid).order_by(Submission.round)
            )
        )

    async def submissions_by_uuid(self, uuids: list[UUID]) -> dict[UUID, Submission]:
        if not uuids:
            return {}
        rows = await self.session.scalars(select(Submission).where(Submission.uuid.in_(uuids)))
        return {x.uuid: x for x in rows}

    async def last_activity(self, process_uuids: list[UUID]) -> dict[UUID, datetime]:
        """每条流程最近一条事件的时间（流程列表的「更新」）。"""
        if not process_uuids:
            return {}
        rows = await self.session.execute(
            select(ProcessEvent.process_uuid, func.max(ProcessEvent.created_at))
            .where(ProcessEvent.process_uuid.in_(process_uuids))
            .group_by(ProcessEvent.process_uuid)
        )
        return {u: t for u, t in rows.all()}

    async def reviews(self, n: ProcessNode) -> list[tuple[ReviewRound, list[Vote]]]:
        rounds = list(
            await self.session.scalars(
                select(ReviewRound).where(ReviewRound.node_uuid == n.uuid).order_by(ReviewRound.id)
            )
        )
        votes: dict[UUID, list[Vote]] = defaultdict(list)
        if rounds:
            for v in await self.session.scalars(
                select(Vote).where(Vote.review_uuid.in_([r.uuid for r in rounds])).order_by(Vote.id)
            ):
                votes[v.review_uuid].append(v)
        return [(r, votes[r.uuid]) for r in rounds]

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
        return list(await self.session.scalars(stmt.order_by(ProcessEvent.seq).limit(limit)))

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
        return [(p, n, r) for p, n, r in (await self.session.execute(stmt)).all()]

    async def waiting_counts(self, uid: UUID, project_uuids: Collection[UUID]) -> dict[UUID, int]:
        """{项目: 有几个评审等我}；没有的不在里面。"""
        if not project_uuids:
            return {}
        rows = await self.session.execute(
            self._waiting_for(uid, Process.project_uuid, func.count())
            .where(Process.project_uuid.in_(project_uuids))
            .group_by(Process.project_uuid)
        )
        return {project: int(n) for project, n in rows}

    async def node_context(self, node_uuid: UUID) -> NodeContext:
        """节点协作投递时要的上下文。数字员工还没锁（第一次开工时团队没有可用的数字员工）就现在补锁。"""
        proc, n = await self.node_by_uuid(node_uuid)
        if n.atlas_agent_id is None and n.status == NodeStatus.WORKING:
            table = await self.roles(proc)
            agent = table.agents.get(n.exec_role)
            if agent is not None:
                n.atlas_agent_id, n.agent_uid = agent[1], agent[2]
                await self.session.flush()
        return NodeContext(proc, n)

    async def agent_stats(self, team_uuid: UUID) -> dict[str, dict[str, Any]]:
        """按数字员工汇总：正在做的节点数、完成的节点数、平均几轮通过。"""
        rows = (
            await self.session.execute(
                select(ProcessNode.atlas_agent_id, ProcessNode.status, ProcessNode.round)
                .join(Process, Process.uuid == ProcessNode.process_uuid)
                .where(Process.team_uuid == team_uuid, ProcessNode.atlas_agent_id.is_not(None))
            )
        ).all()
        out: dict[str, dict[str, Any]] = {}
        for agent, status, rnd in rows:
            st = out.setdefault(agent, {"working": 0, "passed": 0, "rounds": 0})
            if status in (NodeStatus.WORKING, NodeStatus.EXIT_REVIEW):
                st["working"] += 1
            elif status in (NodeStatus.PASSED, NodeStatus.EXITED):
                st["passed"] += 1
                st["rounds"] += rnd
        for st in out.values():
            st["avg_rounds"] = round(st.pop("rounds") / st["passed"], 1) if st["passed"] else None
        return out


def _same(a: Any, b: Any) -> bool:
    return (None if empty(a) else a) == (None if empty(b) else b)


def _uids(uids: list[UUID]) -> list[str]:
    return [str(u) for u in uids]


def _jsonable(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items() if v is not None}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value
