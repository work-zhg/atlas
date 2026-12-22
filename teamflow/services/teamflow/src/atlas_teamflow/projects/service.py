"""ProjectService：项目的唯一入口（c4-model/teamflow/code-projects.html）。

    项目        建、改、归档；名字在团队内唯一
    绑定模板    可以绑多个；跟随模板的最新发布版
    分配角色    按模板给模板角色配成员（可以多个）和一个数字员工；只读成员不能担任
    配齐        现算：按最新发布版和团队当前的成员、数字员工；执行角色要有人和数字员工，
                只评审的要有人
    解析角色    给流程运行「现在谁是这个角色」（成员按团队当前级别滤掉只读和已移除的）
    使用权      这个模板各角色当前的成员 × 各执行角色配的数字员工，经团队以接入人的身份授「使用」

★ 模板角色是模板里的概念，和用户中心的系统角色无关；分配是项目里的数据，不写进用户中心。
★ 解析角色、算配齐都是一个项目一次做完：成员、数字员工、分配、模板版本各取一次，和绑了几个模板、
  列几条流程无关。
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import structure
from ..audit import record
from ..errors import Conflict, Invalid, NotFound, TFError
from ..structure.form import FormSpec
from ..teams.service import TeamService
from ..templates.models import FlowTemplate, TemplateVersion
from ..templates.service import TemplateService
from .models import Project, ProjectRole, ProjectTemplate

__all__ = ["BoundTemplate", "ProjectService", "Readiness", "RoleTable"]

log = logging.getLogger("atlas_teamflow.projects")


@dataclass(frozen=True)
class Readiness:
    """按最新发布版算的配齐情况。"""

    #: [(角色键, 缺什么：no_member / no_agent)]；没发布过的是 [("", "not_published")]
    missing: list[tuple[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


@dataclass(frozen=True)
class BoundTemplate:
    """项目绑定的一个模板：模板、最新发布版（没发布过是 None）、角色分配、配齐了没有。"""

    template: FlowTemplate
    version: TemplateVersion | None
    assignments: list[ProjectRole]
    readiness: Readiness


@dataclass(frozen=True)
class RoleTable:
    """现在谁是这个角色：成员（已按团队当前级别过滤）、数字员工（团队数字员工的 uuid、
    Atlas 编号、在用户中心的用户 id）。"""

    members: dict[str, list[UUID]]
    agents: dict[str, tuple[UUID, str, UUID | None] | None]

    def people(self) -> list[UUID]:
        out: list[UUID] = []
        for uids in self.members.values():
            out.extend(u for u in uids if u not in out)
        return out


class ProjectService:
    def __init__(
        self, session: AsyncSession, teams: TeamService, templates: TemplateService
    ) -> None:
        self.session = session
        self.teams = teams
        self.templates = templates

    # ───────────────────────────── 项目

    async def get(self, project_uuid: UUID) -> Project:
        p = await self.session.scalar(select(Project).where(Project.uuid == project_uuid))
        if p is None:
            raise NotFound("PROJECT_NOT_FOUND", "项目不存在")
        return p

    async def of_team(self, team_uuid: UUID, *, include_archived: bool = False) -> list[Project]:
        """团队的全部项目。

        ★ 不分页：左侧二级菜单就是这份列表，要整份显示；一个团队的项目由管理员建，几个到几十个，
          做完的归档。
        """
        stmt = select(Project).where(Project.team_uuid == team_uuid).order_by(Project.id)
        if not include_archived:
            stmt = stmt.where(Project.status == "active")
        return list(await self.session.scalars(stmt))

    async def _check_name(self, team_uuid: UUID, name: str, exclude: UUID | None = None) -> str:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise Invalid("VALIDATION_FAILED", "项目名称必填，最多 64 个字")
        stmt = select(Project.uuid).where(Project.team_uuid == team_uuid, Project.name == name)
        if exclude:
            stmt = stmt.where(Project.uuid != exclude)
        if await self.session.scalar(stmt):
            raise Conflict("NAME_CONFLICT", "团队里已经有同名的项目")
        return name

    async def create(
        self, team_uuid: UUID, name: str, description: str | None, *, actor: UUID
    ) -> Project:
        await self.teams.get(team_uuid)
        p = Project(
            team_uuid=team_uuid,
            name=await self._check_name(team_uuid, name),
            description=(description or "").strip()[:500] or None,
            created_by=actor,
            updated_by=actor,
        )
        self.session.add(p)
        record(self.session, actor, "project.create", "project", p.uuid, p.name)
        await self.session.flush()
        return p

    async def update(self, project_uuid: UUID, meta: dict[str, Any], *, actor: UUID) -> Project:
        p = await self.get(project_uuid)
        if "name" in meta and meta["name"] != p.name:
            p.name = await self._check_name(p.team_uuid, meta["name"], exclude=p.uuid)
        if "description" in meta:
            p.description = (meta["description"] or "").strip()[:500] or None
        if "archived" in meta:
            p.status = "archived" if meta["archived"] else "active"
        p.version += 1
        p.updated_by = actor
        record(self.session, actor, "project.update", "project", p.uuid, p.name)
        await self.session.flush()
        return p

    # ───────────────────────────── 绑定模板

    async def bindings(self, project_uuid: UUID) -> list[ProjectTemplate]:
        return list(
            await self.session.scalars(
                select(ProjectTemplate)
                .where(ProjectTemplate.project_uuid == project_uuid)
                .order_by(ProjectTemplate.id)
            )
        )

    async def find_binding(self, project_uuid: UUID, template_uuid: UUID) -> ProjectTemplate | None:
        return await self.session.scalar(
            select(ProjectTemplate).where(
                ProjectTemplate.project_uuid == project_uuid,
                ProjectTemplate.template_uuid == template_uuid,
            )
        )

    async def binding(self, project_uuid: UUID, template_uuid: UUID) -> ProjectTemplate:
        b = await self.find_binding(project_uuid, template_uuid)
        if b is None:
            raise NotFound("BINDING_NOT_FOUND", "项目没有绑定这个模板")
        return b

    async def projects_using(self, template_uuids: list[UUID]) -> dict[UUID, list[str]]:
        """模板 → 绑了它、还没归档的项目名（模板列表的卡片上显示用在哪几个项目）。"""
        if not template_uuids:
            return {}
        rows = await self.session.execute(
            select(ProjectTemplate.template_uuid, Project.name)
            .join(Project, Project.uuid == ProjectTemplate.project_uuid)
            .where(ProjectTemplate.template_uuid.in_(template_uuids), Project.status == "active")
            .order_by(Project.name)
        )
        out: dict[UUID, list[str]] = {}
        for tid, name in rows:
            out.setdefault(tid, []).append(name)
        return out

    async def agents_on_form_templates(self, team_uuid: UUID) -> set[UUID]:
        """本团队还没归档的项目里，担任了带表单模板（最新发布版有表单字段）某个角色的数字员工
        （tf_team_agent.uuid）。

        团队页据此提示「还不能读、改流程信息」：这件事只和带表单的模板有关，别的数字员工不提示
        （TeamFlow 走查 2026-12-16 #8）。
        """
        rows = await self.session.execute(
            select(ProjectTemplate.template_uuid, ProjectRole.assignee_uuid)
            .join(ProjectRole, ProjectRole.binding_uuid == ProjectTemplate.uuid)
            .join(Project, Project.uuid == ProjectTemplate.project_uuid)
            .where(
                Project.team_uuid == team_uuid,
                Project.status == "active",
                ProjectRole.assignee_type == "agent",
            )
        )
        by_template: dict[UUID, set[UUID]] = {}
        for tid, agent in rows:
            by_template.setdefault(tid, set()).add(agent)
        out: set[UUID] = set()
        for tid, v in (await self.templates.latest_published_many(by_template)).items():
            if FormSpec(v.structure.get("form")).fields:
                out |= by_template[tid]
        return out

    async def bind(
        self, project_uuid: UUID, template_uuid: UUID, *, actor: UUID
    ) -> ProjectTemplate:
        """只能绑本团队已经发布过的模板。"""
        p = await self.get(project_uuid)
        t = await self.templates.get(template_uuid)
        if t.team_uuid != p.team_uuid:
            raise Invalid("TEMPLATE_OTHER_TEAM", "只能绑定本团队的模板")
        if t.latest_version_no == 0:
            raise Invalid("TEMPLATE_NOT_PUBLISHED", "模板还没发布过，发布后才能绑定")
        existing = await self.find_binding(p.uuid, t.uuid)
        if existing:
            return existing
        b = ProjectTemplate(project_uuid=p.uuid, template_uuid=t.uuid)
        self.session.add(b)
        record(self.session, actor, "project.bind", "project", p.uuid, p.name, template=t.name)
        await self.session.flush()
        return b

    async def unbind(self, project_uuid: UUID, template_uuid: UUID, *, actor: UUID) -> None:
        """有进行中的流程时不能解绑（接口层查）；已结束的流程解析角色时当作没人担任。"""
        p = await self.get(project_uuid)
        b = await self.binding(p.uuid, template_uuid)
        await self.session.delete(b)
        record(
            self.session,
            actor,
            "project.unbind",
            "project",
            p.uuid,
            p.name,
            template=str(template_uuid),
        )
        await self.session.flush()

    # ───────────────────────────── 分配角色

    async def _assignments(
        self, project_uuid: UUID, template_uuids: Collection[UUID]
    ) -> dict[UUID, list[ProjectRole]]:
        """{模板: 它在这个项目里的角色分配}；没绑定的模板是空列表。"""
        out: dict[UUID, list[ProjectRole]] = {t: [] for t in template_uuids}
        if out:
            rows = await self.session.execute(
                select(ProjectTemplate.template_uuid, ProjectRole)
                .join(ProjectRole, ProjectRole.binding_uuid == ProjectTemplate.uuid)
                .where(
                    ProjectTemplate.project_uuid == project_uuid,
                    ProjectTemplate.template_uuid.in_(template_uuids),
                )
                .order_by(ProjectRole.role_key, ProjectRole.sort, ProjectRole.id)
            )
            for tid, role in rows:
                out[tid].append(role)
        return out

    async def assign(
        self,
        project_uuid: UUID,
        template_uuid: UUID,
        role_key: str,
        members: list[UUID],
        agent: UUID | None,
        *,
        actor: UUID,
    ) -> list[str]:
        """整体替换一个角色的分配。返回提示（如授使用权失败）。

        成员只能选本团队读写以上的人，数字员工只能选本团队接入的、能用的。只影响还没开工的节点
        （开工时锁数字员工）；执行人不锁，换人立刻生效。
        """
        p = await self.get(project_uuid)
        b = await self.binding(p.uuid, template_uuid)
        v = await self.templates.latest_published(template_uuid)
        if v is None or role_key not in (v.structure.get("roles") or {}):
            raise Invalid("ROLE_NOT_IN_TEMPLATE", "模板最新发布版里没有这个角色")
        writers = {m.uid for m in await self.teams.members(p.team_uuid, "WRITE")}
        bad = [str(u) for u in members if u not in writers]
        if bad:
            raise Invalid("NOT_TEAM_WRITER", "只能选本团队读写以上的成员", users=bad)
        if agent is not None:
            ta = await self.teams.agent(p.team_uuid, agent)
            if not ta.available:
                raise Invalid("AGENT_UNAVAILABLE", f"数字员工「{ta.name}」现在不能用")
        await self.session.execute(
            delete(ProjectRole).where(
                ProjectRole.binding_uuid == b.uuid, ProjectRole.role_key == role_key
            )
        )
        for i, uid in enumerate(dict.fromkeys(members)):
            self.session.add(
                ProjectRole(
                    binding_uuid=b.uuid,
                    role_key=role_key,
                    assignee_type="user",
                    assignee_uuid=uid,
                    sort=i,
                )
            )
        if agent is not None:
            self.session.add(
                ProjectRole(
                    binding_uuid=b.uuid,
                    role_key=role_key,
                    assignee_type="agent",
                    assignee_uuid=agent,
                )
            )
        record(
            self.session,
            actor,
            "project.assign",
            "project",
            p.uuid,
            p.name,
            template=str(template_uuid),
            role=role_key,
            members=len(members),
            agent=agent,
        )
        await self.session.flush()
        # 给新加的人、新换的数字员工补授使用权（已经有的跳过）
        try:
            await self.grant_use(p.uuid, template_uuid, v.structure)
        except TFError as exc:
            log.warning("分配角色后授使用权失败：%s", exc.message)
            return [
                f"给数字员工授使用权失败：{exc.message}（请让接入人确认他还是数字员工的 Owner）"
            ]
        return []

    # ───────────────────────────── 配齐与解析

    async def resolve_many(
        self, project_uuid: UUID, wanted: Mapping[UUID, tuple[UUID, dict[str, Any]]]
    ) -> dict[UUID, RoleTable]:
        """现在谁是这些角色。wanted：{随便一个键（如流程锁定的版本）: (模板, 带角色表的结构)}。

        没绑定的模板（流程结束后解绑了），各角色当作没人担任。会问用户中心一次。
        """
        if not wanted:
            return {}
        p = await self.get(project_uuid)
        assigned = await self._assignments(p.uuid, {tid for tid, _ in wanted.values()})
        writers = {m.uid for m in await self.teams.members(p.team_uuid, "WRITE")}
        # 停用的、已经从团队移除的数字员工不算
        usable = {
            ta.uuid: (ta.uuid, ta.atlas_agent_id, ta.agent_uid)
            for ta in await self.teams.agents(p.team_uuid)
            if ta.available
        }
        out: dict[UUID, RoleTable] = {}
        for key, (tid, s) in wanted.items():
            table = RoleTable(
                members={role: [] for role in s.get("roles") or {}},
                agents={role: None for role in s.get("roles") or {}},
            )
            for a in assigned[tid]:
                if a.role_key not in table.members:
                    continue
                if a.assignee_type == "agent":
                    table.agents[a.role_key] = usable.get(a.assignee_uuid)
                elif a.assignee_uuid in writers:
                    table.members[a.role_key].append(a.assignee_uuid)
            out[key] = table
        return out

    async def resolve(
        self, project_uuid: UUID, template_uuid: UUID, s: dict[str, Any]
    ) -> RoleTable:
        """现在谁是 s（流程锁定的版本，或最新发布版）里的各个角色。"""
        wanted = {template_uuid: (template_uuid, s)}
        return (await self.resolve_many(project_uuid, wanted))[template_uuid]

    async def bound(self, project_uuid: UUID) -> list[BoundTemplate]:
        """项目绑定的模板，各自的最新发布版、角色分配、配齐了没有（按绑定先后）。"""
        ids = [b.template_uuid for b in await self.bindings(project_uuid)]
        templates = await self.templates.get_many(ids)
        latest = await self.templates.latest_published_many(ids)
        assigned = await self._assignments(project_uuid, ids)
        tables = await self.resolve_many(
            project_uuid, {tid: (tid, v.structure) for tid, v in latest.items()}
        )
        return [
            BoundTemplate(
                template=templates[tid],
                version=latest.get(tid),
                assignments=assigned[tid],
                readiness=(
                    _readiness(latest[tid].structure, tables[tid])
                    if tid in latest
                    else Readiness([("", "not_published")])
                ),
            )
            for tid in ids
        ]

    async def launchable(self, project_uuid: UUID) -> list[BoundTemplate]:
        """能用来发起的模板：配齐了，团队和项目都没归档、模板没归档。"""
        p = await self.get(project_uuid)
        if p.status != "active" or not await self.teams.accepting(p.team_uuid):
            return []
        return [
            b for b in await self.bound(p.uuid) if b.readiness.ok and b.template.status == "active"
        ]

    async def grant_use(self, project_uuid: UUID, template_uuid: UUID, s: dict[str, Any]) -> None:
        """这个模板各角色当前的成员 × 各执行角色配的数字员工 → 授「使用」。"""
        p = await self.get(project_uuid)
        table = await self.resolve(p.uuid, template_uuid, s)
        agents = [a[0] for a in table.agents.values() if a is not None]
        await self.teams.grant_use(p.team_uuid, list(dict.fromkeys(agents)), table.people())


def _readiness(s: dict[str, Any], table: RoleTable) -> Readiness:
    """执行角色要有人和数字员工，只评审的要有人。"""
    missing: list[tuple[str, str]] = []
    exec_roles = structure.exec_roles(s)
    for key in dict.fromkeys([*exec_roles, *structure.review_roles(s)]):
        if not table.members.get(key):
            missing.append((key, "no_member"))
        elif key in exec_roles and table.agents.get(key) is None:
            missing.append((key, "no_agent"))
    return Readiness(missing)
