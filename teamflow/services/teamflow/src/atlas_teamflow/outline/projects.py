from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_base import lined
from pydantic import BaseModel

from ..access import Action
from ..errors import Invalid, NotFound
from ..i18n import t
from ..projects.models import Project
from ..projects.service import BoundTemplate, ProjectService, RoleChange
from ..structure import FlowStructure
from ..structure.form import START, FieldSpec, FieldType
from ..teams.members import TeamMember
from ..teams.models import DigitalEmployee
from ..teams.service import TeamService
from ..templates.models import FlowTemplate
from ..templates.service import TemplateService
from .links import Links
from .reach import Ability, Reach
from .templates import MissingRoleOut, missing_out

__all__ = [
    "PersonNameOut",
    "ProjectConfiguredOut",
    "ProjectOutlineOut",
    "ProjectOutlines",
    "RoleIn",
    "people_named",
]


class RoleIn(BaseModel):
    """一个角色配谁：成员和数字员工只写要改的，没写的不变。"""

    role: str
    members: list[str] | None = None
    agent: str | None = None


class PersonNameOut(TypedDict):
    name: str
    account: str


class RoleStaffOut(TypedDict):
    """一个角色现在是谁。needs_agent 表示它要执行步骤，除了成员还要一个数字员工。"""

    role: str
    needs_agent: bool
    members: list[str]
    agent: str | None


class StartFieldOut(TypedDict):
    """发起时要填的一个字段。"""

    name: str
    type: FieldType
    required: bool
    help: NotRequired[str]
    options: NotRequired[list[str]]
    unit: NotRequired[str]
    default: NotRequired[Any]


class BoundOut(TypedDict):
    """项目里用着的一个模板。ready 才能发起，missing 是还缺什么。"""

    template: str
    version_no: int
    ready: bool
    missing: list[MissingRoleOut]
    roles: list[RoleStaffOut]
    form: list[StartFieldOut]


class AgentChoiceOut(TypedDict):
    name: str
    description: str | None
    skills: list[str]


class ProjectOutlineOut(TypedDict):
    """一个项目：用着哪些模板，可以选的人和数字员工。"""

    name: str
    team: str
    description: str | None
    can: list[Ability]
    templates: list[BoundOut]
    other_templates: list[str]
    members: list[PersonNameOut]
    agents: list[AgentChoiceOut]
    link: str | None


class ProjectConfiguredOut(TypedDict):
    """配好以后的样子。warnings 是配好了但还有要处理的事。"""

    project: str
    created: bool
    template: BoundOut
    warnings: list[str]
    link: str | None


def people_named(people: Iterable[TeamMember], name: str) -> list[TeamMember]:
    wanted = name.strip().casefold()
    by_account = [m for m in people if m.account.casefold() == wanted]
    return by_account or [m for m in people if m.name.casefold() == wanted]


class ProjectOutlines:
    def __init__(
        self,
        reach: Reach,
        links: Links,
        teams: TeamService,
        templates: TemplateService,
        projects: ProjectService,
    ) -> None:
        self._reach = reach
        self._links = links
        self._teams = teams
        self._templates = templates
        self._projects = projects

    async def read(self, ref: str, team_name: str | None) -> ProjectOutlineOut:
        team = await self._reach.team(team_name) if team_name else None
        project = await self._reach.project(ref, team)
        team = await self._teams.get(project.team_uuid)
        bound = await self._projects.bound(project.uuid)
        people = await self._teams.members(team.uuid, "WRITE")
        cards = await self._teams.agent_cards(team.uuid)
        used = {b.template.uuid for b in bound}
        abilities = await self._reach.abilities([team.uuid])
        return {
            "name": project.name,
            "team": team.name,
            "description": project.description,
            "can": abilities[team.uuid],
            "templates": [_bound_out(b, people, [row for row, _ in cards]) for b in bound],
            "other_templates": [
                row.name
                for row in await self._templates.of_team(team.uuid)
                if row.latest_version_no and row.uuid not in used
            ],
            "members": [{"name": m.name, "account": m.account} for m in people],
            "agents": [
                {
                    "name": row.name,
                    "description": row.description,
                    "skills": card.skills if card else [],
                }
                for row, card in cards
                if row.available
            ],
            "link": self._links.project(project.uuid),
        }

    async def configure(
        self,
        ref: str,
        template_ref: str,
        roles: Sequence[RoleIn],
        *,
        create: bool = False,
        description: str | None = None,
    ) -> ProjectConfiguredOut:
        template = await self._reach.template(template_ref)
        await self._reach.require(Action.FLOW_CONFIG, template.team_uuid)
        actor = self._reach.who.uid
        found = await self._reach.projects(ref, template.team_uuid)
        if not found and not create:
            raise NotFound("PROJECT_NOT_FOUND", t("outline.noProjectYet", project=ref))
        project = (
            found[0]
            if found
            else await self._projects.create(template.team_uuid, ref, description, actor=actor)
        )
        await self._projects.bind(project.uuid, template.uuid, actor=actor)
        changes = await self._changes(template, roles)
        warnings = (
            await self._projects.assign_many(project.uuid, template.uuid, changes, actor=actor)
            if changes
            else []
        )
        return {
            "project": project.name,
            "created": not found,
            "template": await self._staffed(project, template),
            "warnings": warnings,
            "link": self._links.staffing(project.uuid),
        }

    async def _staffed(self, project: Project, template: FlowTemplate) -> BoundOut:
        bound = await self._projects.bound(project.uuid)
        people = await self._teams.members(project.team_uuid, "WRITE")
        agents = await self._teams.agents(project.team_uuid)
        [mine] = [b for b in bound if b.template.uuid == template.uuid]
        return _bound_out(mine, people, agents)

    async def _changes(
        self, template: FlowTemplate, roles: Sequence[RoleIn]
    ) -> dict[str, RoleChange]:
        if not roles:
            return {}
        latest = await self._templates.latest_published(template.uuid)
        structure = latest.structure if latest else {}
        picker = _Picker(
            keys={name: key for key, name in (structure.get("roles") or {}).items()},
            executes=FlowStructure(structure).exec_roles(),
            people=await self._teams.members(template.team_uuid),
            agents=await self._teams.agents(template.team_uuid),
        )
        out: dict[str, RoleChange] = {}
        for role in roles:
            if (key := picker.key(role.role)) is not None:
                out[key] = picker.change(key, role)
        if picker.problems:
            raise Invalid("ASSIGNEES_UNCLEAR", lined(picker.problems))
        return out


class _Picker:
    def __init__(
        self,
        *,
        keys: dict[str, str],
        executes: Collection[str],
        people: Sequence[TeamMember],
        agents: Sequence[DigitalEmployee],
    ) -> None:
        self._keys = keys
        self._executes = executes
        self._people = people
        self._agents = agents
        self._seen: set[str] = set()
        self.problems: list[str] = []

    def key(self, role: str) -> str | None:
        key = self._keys.get(role.strip())
        if key is None:
            self.problems.append(t("outline.roleNotPublished", role=role, roles=list(self._keys)))
        elif key in self._seen:
            self.problems.append(t("outline.nameTwice", names=[role]))
        self._seen.add(key or "")
        return key

    def change(self, key: str, given: RoleIn) -> RoleChange:
        members = [m for name in given.members or [] if (m := self._member(name)) is not None]
        agent = self._agent(key, given) if (given.agent or "").strip() else None
        return RoleChange(members or None, agent, keep_agent=agent is None)

    def _member(self, name: str) -> UUID | None:
        found = people_named(self._people, name)
        if len(found) > 1:
            accounts = [m.account for m in found]
            self.problems.append(t("outline.manyPeople", name=name, accounts=accounts))
        elif not found:
            self.problems.append(t("outline.notMember", name=name))
        elif found[0].level == "READ":
            self.problems.append(t("outline.onlyReads", name=name))
        else:
            return found[0].uid
        return None

    def _agent(self, key: str, given: RoleIn) -> UUID | None:
        name = (given.agent or "").strip()
        found = [a for a in self._agents if a.name.casefold() == name.casefold()]
        if key not in self._executes:
            self.problems.append(t("outline.agentNotNeeded", role=given.role))
        elif not found:
            self.problems.append(t("outline.noAgent", agent=name))
        elif len(found) > 1:
            self.problems.append(t("outline.manyAgents", agent=name))
        elif not found[0].available:
            self.problems.append(t("project.agentUnavailable", agent=name))
        else:
            return found[0].uuid
        return None


def _bound_out(
    b: BoundTemplate, people: Sequence[TeamMember], agents: Sequence[DigitalEmployee]
) -> BoundOut:
    structure = b.version.structure if b.version else {}
    flow = FlowStructure(structure)
    roles: dict[str, str] = structure.get("roles") or {}
    names = {m.uid: m.name for m in people}
    known = {a.uuid: a.name for a in agents if a.available}
    executes = flow.exec_roles()
    staff: list[RoleStaffOut] = []
    for key in dict.fromkeys([*executes, *flow.review_roles()]):
        given = b.roles.get(key)
        staff.append(
            {
                "role": roles.get(key, key),
                "needs_agent": key in executes,
                "members": [names[u] for u in given.members if u in names] if given else [],
                "agent": known.get(given.agent) if given and given.agent else None,
            }
        )
    return {
        "template": b.template.name,
        "version_no": b.version.version_no if b.version else 0,
        "ready": b.readiness.ok and b.template.status == "active",
        "missing": missing_out(b.readiness, roles),
        "roles": staff,
        "form": _start_form(flow),
    }


def _start_form(flow: FlowStructure) -> list[StartFieldOut]:
    form = flow.form
    required = {f.key for f in form.required_at(START)}
    allowed = form.editable_at(START)
    return [
        _start_field(f, f.key in required)
        for f in (form.fields if allowed is None else allowed)
        if f.type != "file"
    ]


def _start_field(f: FieldSpec, required: bool) -> StartFieldOut:
    raw = f.json()
    out: StartFieldOut = {"name": f.label, "type": raw["type"], "required": required}
    if f.help:
        out["help"] = f.help
    if f.options:
        out["options"] = list(f.options)
    if f.unit:
        out["unit"] = f.unit
    if f.default is not None:
        out["default"] = f.default
    return out
