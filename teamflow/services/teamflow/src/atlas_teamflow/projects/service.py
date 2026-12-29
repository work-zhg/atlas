from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..errors import Conflict, Invalid, NotFound, TFError
from ..i18n import t
from ..structure import FlowStructure
from ..teams.service import TeamService
from ..templates.models import FlowTemplate, TemplateVersion
from ..templates.service import TemplateService
from .models import Project, ProjectRole, RoleAssignment, TemplateBinding
from .repository import ProjectRepository

__all__ = [
    "BoundTemplate",
    "MissingWhat",
    "ProjectService",
    "Readiness",
    "RoleChange",
    "RoleTable",
]

log = logging.getLogger("atlas_teamflow.projects")


type MissingWhat = Literal["no_member", "no_agent", "not_published"]


@dataclass(frozen=True)
class Readiness:
    missing: list[tuple[str, MissingWhat]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


@dataclass(frozen=True)
class BoundTemplate:
    template: FlowTemplate
    version: TemplateVersion | None
    roles: dict[str, RoleAssignment]
    readiness: Readiness


@dataclass(frozen=True)
class RoleChange:
    members: list[UUID] | None = None
    agent: UUID | None = None
    keep_agent: bool = False

    def replaces(self) -> list[str]:
        return [
            *(["user"] if self.members is not None else []),
            *([] if self.keep_agent else ["agent"]),
        ]


@dataclass(frozen=True)
class RoleTable:
    members: dict[str, list[UUID]]
    agents: dict[str, tuple[UUID, str, UUID | None] | None]

    def people(self) -> list[UUID]:
        out: list[UUID] = []
        for uids in self.members.values():
            out.extend(u for u in uids if u not in out)
        return out


class ReadinessRule:
    @staticmethod
    def missing(structure: FlowStructure, table: RoleTable) -> Readiness:
        out: list[tuple[str, MissingWhat]] = []
        exec_roles = structure.exec_roles()
        for key in dict.fromkeys([*exec_roles, *structure.review_roles()]):
            if not table.members.get(key):
                out.append((key, "no_member"))
            elif key in exec_roles and table.agents.get(key) is None:
                out.append((key, "no_agent"))
        return Readiness(out)


class ProjectService:
    def __init__(
        self, session: AsyncSession, teams: TeamService, templates: TemplateService
    ) -> None:
        self.session = session
        self.repo = ProjectRepository(session)
        self.teams = teams
        self.templates = templates

    async def get(self, project_uuid: UUID) -> Project:
        p = await self.repo.get(project_uuid)
        if p is None:
            raise NotFound("PROJECT_NOT_FOUND", t("project.missing"))
        return p

    async def of_team(self, team_uuid: UUID, *, include_archived: bool = False) -> list[Project]:
        return await self.repo.of_team(team_uuid, include_archived=include_archived)

    async def _check_name(self, team_uuid: UUID, name: str, exclude: UUID | None = None) -> str:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise Invalid("VALIDATION_FAILED", t("project.badName"))
        if await self.repo.by_name(team_uuid, name, exclude=exclude):
            raise Conflict("NAME_CONFLICT", t("project.nameTaken"))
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
        self.repo.add(p)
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

    async def bindings(self, project_uuid: UUID) -> list[TemplateBinding]:
        return await self.repo.bindings(project_uuid)

    async def binding(self, project_uuid: UUID, template_uuid: UUID) -> TemplateBinding:
        b = await self.repo.binding(project_uuid, template_uuid)
        if b is None:
            raise NotFound("BINDING_NOT_FOUND", t("project.notBound"))
        return b

    async def projects_using(self, template_uuids: list[UUID]) -> dict[UUID, list[str]]:
        return await self.repo.projects_using(template_uuids)

    async def bind(
        self, project_uuid: UUID, template_uuid: UUID, *, actor: UUID
    ) -> TemplateBinding:
        p = await self.get(project_uuid)
        template = await self.templates.get(template_uuid)
        if template.team_uuid != p.team_uuid:
            raise Invalid("TEMPLATE_OTHER_TEAM", t("project.otherTeam"))
        if template.latest_version_no == 0:
            raise Invalid("TEMPLATE_NOT_PUBLISHED", t("project.notPublished"))
        existing = await self.repo.binding(p.uuid, template.uuid)
        if existing:
            return existing
        b = TemplateBinding(project_uuid=p.uuid, template_uuid=template.uuid)
        self.repo.add(b)
        record(
            self.session, actor, "project.bind", "project", p.uuid, p.name, template=template.name
        )
        await self.session.flush()
        return b

    async def unbind(self, project_uuid: UUID, template_uuid: UUID, *, actor: UUID) -> None:
        p = await self.get(project_uuid)
        b = await self.binding(p.uuid, template_uuid)
        await self.repo.remove_binding(b)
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

    async def assign(
        self,
        project_uuid: UUID,
        template_uuid: UUID,
        role_key: str,
        change: RoleChange,
        *,
        actor: UUID,
    ) -> list[str]:
        members, agent = change.members or [], change.agent
        p = await self.get(project_uuid)
        b = await self.binding(p.uuid, template_uuid)
        v = await self.templates.latest_published(template_uuid)
        if v is None or role_key not in (v.structure.get("roles") or {}):
            raise Invalid("ROLE_NOT_IN_TEMPLATE", t("project.noRole"))
        writers = (
            {m.uid for m in await self.teams.members(p.team_uuid, "WRITE")} if members else set()
        )
        bad = [str(u) for u in members if u not in writers]
        if bad:
            raise Invalid("NOT_TEAM_WRITER", t("project.onlyWriters"), users=bad)
        if agent is not None:
            ta = await self.teams.agent(p.team_uuid, agent)
            if not ta.available:
                raise Invalid("AGENT_UNAVAILABLE", t("project.agentUnavailable", agent=ta.name))
        await self.repo.clear_role(b.uuid, role_key, change.replaces())
        for i, uid in enumerate(dict.fromkeys(members)):
            self.repo.add(
                ProjectRole(
                    binding_uuid=b.uuid,
                    role_key=role_key,
                    assignee_type="user",
                    assignee_uuid=uid,
                    sort=i,
                )
            )
        if agent is not None:
            self.repo.add(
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
            **({} if change.members is None else {"members": len(members)}),
            **({} if change.keep_agent else {"agent": agent}),
        )
        await self.session.flush()
        try:
            await self.grant_use(p.uuid, template_uuid, v.structure)
        except TFError as exc:
            log.warning("分配角色后授使用权失败：%s", exc.message)
            return [t("project.grantFailed", message=exc.message)]
        return []

    async def resolve_many(
        self, project_uuid: UUID, wanted: Mapping[UUID, tuple[UUID, dict[str, Any]]]
    ) -> dict[UUID, RoleTable]:
        if not wanted:
            return {}
        p = await self.get(project_uuid)
        assigned = await self.repo.assignments(p.uuid, {tid for tid, _ in wanted.values()})
        writers = {m.uid for m in await self.teams.members(p.team_uuid, "WRITE")}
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
            for role, a in assigned[tid].items():
                if role not in table.members:
                    continue
                table.members[role] = [u for u in a.members if u in writers]
                table.agents[role] = usable.get(a.agent) if a.agent else None
            out[key] = table
        return out

    async def resolve(
        self, project_uuid: UUID, template_uuid: UUID, s: dict[str, Any]
    ) -> RoleTable:
        wanted = {template_uuid: (template_uuid, s)}
        return (await self.resolve_many(project_uuid, wanted))[template_uuid]

    async def bound(self, project_uuid: UUID) -> list[BoundTemplate]:
        ids = [b.template_uuid for b in await self.bindings(project_uuid)]
        templates = await self.templates.get_many(ids)
        latest = await self.templates.latest_published_many(ids)
        assigned = await self.repo.assignments(project_uuid, ids)
        tables = await self.resolve_many(
            project_uuid, {tid: (tid, v.structure) for tid, v in latest.items()}
        )
        return [
            BoundTemplate(
                template=templates[tid],
                version=latest.get(tid),
                roles=assigned[tid],
                readiness=(
                    ReadinessRule.missing(FlowStructure(latest[tid].structure), tables[tid])
                    if tid in latest
                    else Readiness([("", "not_published")])
                ),
            )
            for tid in ids
        ]

    async def launchable(self, project_uuid: UUID) -> list[BoundTemplate]:
        p = await self.get(project_uuid)
        if p.status != "active" or not await self.teams.accepting(p.team_uuid):
            return []
        return [
            b for b in await self.bound(p.uuid) if b.readiness.ok and b.template.status == "active"
        ]

    async def grant_use(self, project_uuid: UUID, template_uuid: UUID, s: dict[str, Any]) -> None:
        p = await self.get(project_uuid)
        table = await self.resolve(p.uuid, template_uuid, s)
        agents = [a[0] for a in table.agents.values() if a is not None]
        await self.teams.grant_use(p.team_uuid, list(dict.fromkeys(agents)), table.people())
