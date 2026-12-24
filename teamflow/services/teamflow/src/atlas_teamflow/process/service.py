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
★ 改表单也锁流程行：「交过的必填字段不能清空」要看节点状态，两边在同一把锁里判断。

这里管入口：判断谁能做、锁流程行、记操作。推进规则在 advancer.py，表单值在 form_values.py，
查询在 repository.py。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..projects.service import ProjectService, RoleTable
from ..space.service import FlowSpaces, SpacePath
from ..structure import FlowStructure
from ..structure.form import Stage, Violation
from ..templates.service import TemplateService
from .advancer import Advancer, Run
from .events import EventWriter
from .form_values import FormValues, FormView, People, raise_violations
from .models import Process, ProcessEvent, ProcessNode, ReviewRound, Submission, Vote
from .port import NodeWork
from .repository import AgentStats, ProcessRepository
from .status import NodeStatus, ProcessStatus, ReviewStatus

__all__ = ["NodeContext", "ProcessService"]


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
    ) -> None:
        self.session = session
        self.projects = projects
        self.templates = templates
        self.spaces = spaces
        self._repo = ProcessRepository(session)
        self._events = EventWriter(session, notices)
        self._work: NodeWork
        self._advancer: Advancer
        #: 团队里能选的人（按团队），锁外取好、锁里只用（一个请求一个服务实例）
        self._people: dict[UUID, People] = {}

    def bind_work(self, work: NodeWork) -> None:
        """节点协作在组装时放进来：它也依赖流程运行，两边不能都在构造时给（api/deps.py）。"""
        self._work = work
        self._advancer = Advancer(self._repo, self._events, self.spaces, work)

    # ───────────────────────────── 读取

    async def get(self, process_uuid: UUID, *, lock: bool = False) -> Process:
        return await self._repo.get(process_uuid, lock=lock)

    async def structure_of(self, proc: Process) -> dict[str, Any]:
        return (await self.templates.version(proc.template_version_uuid)).structure

    async def nodes_of(self, process_uuids: Collection[UUID]) -> dict[UUID, list[ProcessNode]]:
        return await self._repo.nodes_of(process_uuids)

    async def node(self, proc: Process, node_id: str) -> ProcessNode:
        return await self._repo.node(proc, node_id)

    async def node_by_uuid(self, node_uuid: UUID) -> tuple[Process, ProcessNode]:
        return await self._repo.node_by_uuid(node_uuid)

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

    async def _locked(self, process_uuid: UUID) -> Process:
        """锁住流程行，流程还在进行中。"""
        proc = await self._repo.get(process_uuid, lock=True)
        self._require_running(proc)
        return proc

    async def _run(self, proc: Process, table: RoleTable) -> Run:
        """推进要用的东西。成员字段的名字要锁外先取好（_prefetch_people）。"""
        people = self._people.get(proc.team_uuid)
        return Run(
            proc=proc,
            structure=await self.structure_of(proc),
            table=table,
            nodes=await self._repo.nodes(proc),
            names=people.names if people else {},
        )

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
        """给已经锁住流程行的调用方；没锁的用 record。"""
        self._events.emit(proc, type_, node_id, actor=actor, **data)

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
        await self._repo.insert_numbered(proc)
        for nid in FlowStructure(version.structure).node_ids():
            spec = version.structure["nodes"][nid]
            self._repo.add(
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

    async def _start_form(
        self, team_uuid: UUID, s: dict[str, Any], raw: Mapping[str, Any]
    ) -> dict[str, Any]:
        if not FormValues(s).spec.fields:
            return {}
        return FormValues.at_start(s, raw, await self.people_of(team_uuid)).values

    async def begin(self, process_uuid: UUID, node_id: str, *, actor: UUID) -> ProcessNode:
        """首节点由执行人点「开始」：这时才锁数字员工、排开工指令。"""
        pre = await self.get(process_uuid)
        table = await self.roles(pre)
        await self._prefetch_people(pre)
        run = await self._run(await self._locked(process_uuid), table)
        n = _node_in(run.nodes, node_id)
        if node_id not in FlowStructure(run.structure).roots():
            raise Conflict("NOT_ROOT_NODE", "只有第一个节点要手动开始，后面的节点按准入自动开工")
        if n.status != NodeStatus.PENDING:
            raise Conflict("NODE_ALREADY_STARTED", "这个节点已经开始了")
        self._require_executor(table, n, actor)
        await self._advancer.start(run, [n], actor=actor)
        await self.session.flush()
        return n

    # ───────────────────────────── 评审

    async def open_reviews(self, node_uuids: Collection[UUID]) -> dict[UUID, ReviewRound]:
        return await self._repo.open_reviews(node_uuids)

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
        run = await self._run(await self._locked(process_uuid), table)
        n = _node_in(run.nodes, node_id)
        self._require_executor(table, n, actor)
        if n.status == NodeStatus.EXIT_REVIEW:
            rr = await self._repo.open_review(n)
            if rr is None or rr.reviewers:
                raise Conflict("ALREADY_IN_REVIEW", "节点已经在评审中")
            rr.close(ReviewStatus.CANCELLED)
        elif n.status != NodeStatus.WORKING:
            raise Conflict("NODE_NOT_WORKING", "节点不在人机协同中")
        FormValues(run.structure, run.proc.form_values).check_submit(Stage.at(node_id), run.nodes)
        sub = await self._repo.submission_of(n)
        if sub is None:
            sub = Submission(node_uuid=n.uuid, round=n.round, paths=clean, submitted_by=actor)
            self._repo.add(sub)
        else:
            sub.paths, sub.submitted_by = clean, actor
        await self.session.flush()
        self.emit(run.proc, "submission.created", node_id, actor=actor, round=n.round, paths=clean)
        rr = self._advancer.open_review(run, n, "exit", [sub])
        await self._work.freeze(n)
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
        run = await self._run(await self._locked(process_uuid), table)
        n = _node_in(run.nodes, node_id)
        rr = await self._repo.open_review(n)
        if rr is None:
            raise Conflict("NO_OPEN_REVIEW", "节点不在评审中")
        if str(actor) not in rr.reviewers:
            raise Forbidden("NOT_REVIEWER", "你不在这一轮的评审名单里")
        if await self._repo.has_voted(rr, actor):
            raise Conflict("ALREADY_VOTED", "你已经表过态了")
        if decision == "reject":
            comment = _text(comment, "意见", 5000)
            return_to = _return_target(run, n, rr, return_to)
        self._repo.add(
            Vote(
                review_uuid=rr.uuid,
                reviewer=actor,
                decision=decision,
                comment=(comment or "").strip() or None,
                return_to=return_to if decision == "reject" else None,
            )
        )
        self.emit(
            run.proc,
            "vote.cast",
            node_id,
            actor=actor,
            stage=rr.stage,
            decision=decision,
            comment=(comment or "").strip()[:300] or None,
        )
        await self.session.flush()
        if decision == "reject":
            await self._advancer.rejected(run, n, rr, comment or "", return_to, actor=actor)
        elif rr.rule == "any" or await self._repo.approvals(rr) >= len(rr.reviewers):
            await self._advancer.approved(run, n, rr)
        await self.session.flush()
        return n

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
        if FormValues(await self.structure_of(proc)).needs_people:
            await self.people_of(proc.team_uuid)

    async def form(self, process_uuid: UUID, *, node_id: str | None = None) -> FormView:
        """读表单：定义（锁定的版本）、值、进行中的节点还缺什么、哪些交过不能清空；node 给了就再带
        这个阶段要填和能改的字段。"""
        proc = await self.get(process_uuid)
        s = await self.structure_of(proc)
        nodes = await self._repo.nodes(proc)
        if node_id is not None:
            _node_in(nodes, node_id)
        return FormValues(s, proc.form_values).view(
            nodes,
            await self.people_of(proc.team_uuid),
            Stage.at(node_id) if node_id else None,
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
        people = await self.people_of(pre.team_uuid)
        form = FormValues(s)
        values, bad = form.spec.resolve(changes, people=people.by_account)
        if files := form.files_in(values):
            gone = await self.spaces.exists(pre.space_uuid, files)
            bad += [Violation(p, "value", f"流程空间里没有「{p}」") for p in gone]
        raise_violations(bad)
        if agent:
            if node_id is None:
                raise Forbidden("NOT_NODE_AGENT", "只能在节点的会话里改表单")
            await self._require_node_agent(pre, node_id, actor)
        proc = await self._locked(process_uuid)
        nodes = await self._repo.nodes(proc)
        stage: Stage | None = None
        if node_id is not None:
            n = _node_in(nodes, node_id)
            if agent and n.status != NodeStatus.WORKING:
                raise Conflict("NODE_NOT_WORKING", "这个节点不在人机协同中，现在不能改表单")
            stage = Stage.at(node_id)
        # ★ 上锁之后再取当前的值：锁外那份可能已被别人改过
        form = FormValues(s, proc.form_values)
        diff = form.apply(values, stage=stage, nodes=nodes, names=people.names)
        if diff:
            proc.form_values = form.values
            self.emit(
                proc, "form.updated", node_id, actor=actor, changes=diff, by_agent=agent or None
            )
            await self.session.flush()
        return form.view(nodes, people, stage)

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
        proc = await self._locked(process_uuid)
        if proc.started_by != actor and not is_owner:
            raise Forbidden("TERMINATE_DENIED", "只有发起人或团队管理员能终止流程")
        proc.status, proc.finished_at = ProcessStatus.TERMINATED, utcnow()
        await self._advancer.halt(proc, (await self._repo.nodes(proc)).values())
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
        return await self._repo.page(
            project_uuid,
            uid=uid,
            waiting=waiting,
            status=status,
            q=q,
            template_uuid=template_uuid,
            mine=mine,
            limit=limit,
            offset=offset,
        )

    async def running_counts(self, project_uuids: Collection[UUID]) -> dict[UUID, dict[UUID, int]]:
        """{项目: {模板: 进行中的流程数}}；没有进行中的不在里面。"""
        return await self._repo.running_counts(project_uuids)

    async def submissions(self, n: ProcessNode) -> list[Submission]:
        return await self._repo.submissions(n)

    async def submissions_by_uuid(self, uuids: list[UUID]) -> dict[UUID, Submission]:
        return await self._repo.submissions_by_uuid(uuids)

    async def latest_submissions(self, node_uuids: Collection[UUID]) -> dict[UUID, Submission]:
        """{节点: 最近一次提交}；还没提交过的不在里面。"""
        return await self._repo.latest_submissions(node_uuids)

    async def last_activity(self, process_uuids: list[UUID]) -> dict[UUID, datetime]:
        """每条流程最近一条事件的时间（流程列表的「更新」）。"""
        return await self._repo.last_activity(process_uuids)

    async def reviews(self, n: ProcessNode) -> list[tuple[ReviewRound, list[Vote]]]:
        return await self._repo.reviews(n)

    async def events(
        self,
        proc: Process,
        *,
        after: int = 0,
        node_id: str | None = None,
        types: list[str] | None = None,
        limit: int = 500,
    ) -> list[ProcessEvent]:
        return await self._repo.events(proc, after=after, node_id=node_id, types=types, limit=limit)

    async def open_reviews_for(
        self, uid: UUID, *, project_uuid: UUID | None = None
    ) -> list[tuple[Process, ProcessNode, ReviewRound]]:
        """等我评审的（给「等你处理」）。不分页：只有还没表态的，处理完就不在了。"""
        return await self._repo.open_reviews_for(uid, project_uuid=project_uuid)

    async def waiting_counts(self, uid: UUID, project_uuids: Collection[UUID]) -> dict[UUID, int]:
        """{项目: 有几个评审等我}；没有的不在里面。"""
        return await self._repo.waiting_counts(uid, project_uuids)

    async def node_context(self, node_uuid: UUID) -> NodeContext:
        """节点协作投递时要的上下文。数字员工还没锁（第一次开工时团队没有可用的数字员工）就现在补锁。"""
        proc, n = await self._repo.node_by_uuid(node_uuid)
        if n.atlas_agent_id is None and n.status == NodeStatus.WORKING:
            table = await self.roles(proc)
            agent = table.agents.get(n.exec_role)
            if agent is not None:
                n.lock_agent(agent)
                await self.session.flush()
        return NodeContext(proc, n)

    async def agent_stats(self, team_uuid: UUID) -> dict[str, AgentStats]:
        """按数字员工汇总：正在做的节点数、完成的节点数、平均几轮通过。"""
        return await self._repo.agent_stats(team_uuid)


def _node_in(nodes: Mapping[str, ProcessNode], node_id: str) -> ProcessNode:
    if (n := nodes.get(node_id)) is None:
        raise NotFound("NODE_NOT_FOUND", "节点不存在")
    return n


def _return_target(run: Run, n: ProcessNode, rr: ReviewRound, return_to: str | None) -> str | None:
    """驳回时打回到哪个上游；准出驳回不指定 = 本节点下一轮。"""
    if rr.stage == "admit" and not return_to:
        ups = run.deps.get(n.node_id, [])
        if len(ups) != 1:
            raise Invalid("RETURN_TARGET_REQUIRED", "准入不通过要选打回到哪个上游节点")
        return ups[0]
    if return_to and return_to not in FlowStructure(run.structure).ancestors(n.node_id):
        raise Invalid("INVALID_RETURN_TARGET", "只能打回到本节点的上游节点")
    return return_to or None
