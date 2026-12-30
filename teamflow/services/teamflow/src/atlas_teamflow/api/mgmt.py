from __future__ import annotations

from typing import Any, TypedDict
from uuid import UUID

from atlas_ucclient import GrantLevel, Level, SubjectType
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..access import Action, MarketLevel
from ..errors import Conflict
from ..i18n import t
from ..market.models import Category
from ..projects.service import MissingWhat, RoleChange
from ..structure import FlowStructure, StructureOut, structure_out
from ..structure.form import Issue
from ..teams.members import GrantOut
from ..templates.models import TemplateDraft, TemplateVersion
from .deps import AccessDep, Limit, Offset, PrincipalDep, Services, ServicesDep
from .views import (
    AgentCardOut,
    AgentOut,
    MarketOut,
    ProjectOut,
    TeamOut,
    TemplateOut,
    agent_out,
    card_out,
    market_out,
    project_out,
    team_out,
    template_out,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1", tags=["mgmt"])


class Subject(BaseModel):
    type: SubjectType = "USER"
    id: str
    include_sub: bool = False
    level: GrantLevel = "WRITE"


class TeamIn(BaseModel):
    name: str
    description: str | None = None
    members: list[Subject] = Field(default_factory=list)


class TeamPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    version: int | None = None


class ArchiveIn(BaseModel):
    archived: bool


class MembersIn(BaseModel):
    subjects: list[Subject]
    level: GrantLevel = "WRITE"


class LevelIn(BaseModel):
    level: GrantLevel


class AgentIn(BaseModel):
    atlas_agent_id: str


class ChannelsIn(BaseModel):
    wecom: bool = False
    dingtalk: bool = False
    email_digest: bool = True


class TeamPageOut(TypedDict):
    data: list[TeamOut]
    total: int


@router.get("/teams")
async def list_teams(
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    q: str | None = None,
    archived: bool = False,
    limit: Limit = 20,
    offset: Offset = 0,
) -> TeamPageOut:
    visible = await access.visible_teams(p)
    rows, total = await svc.teams.page(
        visible.only, q=q, include_archived=archived, limit=limit, offset=offset
    )
    return {"data": [team_out(t, visible.level(t.uuid)) for t in rows], "total": total}


@router.post("/teams", status_code=201)
async def create_team(
    body: TeamIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamOut:
    await access.require(p, Action.TEAM_CREATE)
    t = await svc.teams.create(
        body.name, body.description, [m.model_dump() for m in body.members], actor=p.uid
    )
    return team_out(t, Level.OWNER)


@router.get("/teams/{team_id}")
async def get_team(team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep) -> TeamOut:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    return team_out(await svc.teams.get(team_id), await access.team_level(p, team_id))


@router.patch("/teams/{team_id}")
async def update_team(
    team_id: UUID, body: TeamPatch, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamOut:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    t = await svc.teams.update(
        team_id, name=body.name, description=body.description, version=body.version, actor=p.uid
    )
    return team_out(t, await access.team_level(p, team_id))


@router.post("/teams/{team_id}/archive")
async def archive_team(
    team_id: UUID, body: ArchiveIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamOut:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    return team_out(await svc.teams.archive(team_id, body.archived, actor=p.uid))


class TeamMemberOut(TypedDict):
    id: str
    name: str
    account: str
    level: GrantLevel


class TeamMembersOut(TypedDict):
    grants: list[GrantOut]
    members: list[TeamMemberOut]


@router.get("/teams/{team_id}/members")
async def team_members(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamMembersOut:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    holders = await svc.teams.members(team_id)
    return {
        "grants": await svc.teams.grants(team_id),
        "members": [
            {"id": str(m.uid), "name": m.name, "account": m.account, "level": m.level}
            for m in holders
        ],
    }


@router.post("/teams/{team_id}/members", status_code=201)
async def add_members(
    team_id: UUID, body: MembersIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    await svc.teams.add_members(
        team_id, [s.model_dump() for s in body.subjects], body.level, actor=p.uid
    )
    return {"ok": True}


@router.patch("/teams/{team_id}/members/{acl_id}")
async def set_member(
    team_id: UUID, acl_id: str, body: LevelIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    await svc.teams.set_member(team_id, acl_id, body.level, actor=p.uid)
    return {"ok": True}


@router.delete("/teams/{team_id}/members/{acl_id}")
async def remove_member(
    team_id: UUID, acl_id: str, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    await svc.teams.remove_member(team_id, acl_id, actor=p.uid)
    return {"ok": True}


@router.get("/teams/{team_id}/agents")
async def team_agents(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> list[AgentOut]:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    stats = await svc.process.agent_stats(team_id)
    return [agent_out(a, stats.get(a.atlas_agent_id)) for a in await svc.teams.agents(team_id)]


@router.get("/teams/{team_id}/agents/cards")
async def agent_cards(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, AgentCardOut]:
    """团队的数字员工在 Agent 平台里现在的样子（技能、模型）：{数字员工 id: 卡片}。

    我在 Agent 平台里看不到的、已经删了的不在里面。单独一个接口：要问 Agent 平台，不拖慢列表。
    """
    await access.require(p, Action.PROCESS_VIEW, team_id)
    rows = await svc.teams.agent_cards(team_id)
    return {str(ta.uuid): card_out(card) for ta, card in rows if card is not None}


class AgentCandidateOut(AgentCardOut):
    added: bool


@router.get("/teams/{team_id}/agents/candidates")
async def agent_candidates(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep, q: str | None = None
) -> list[AgentCandidateOut]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    return [{**card_out(c), "added": added} for c, added in await svc.teams.candidates(team_id, q)]


@router.post("/teams/{team_id}/agents", status_code=201)
async def add_agent(
    team_id: UUID, body: AgentIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> AgentOut:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    return agent_out(await svc.teams.add_agent(team_id, body.atlas_agent_id, actor=p.uid))


@router.post("/teams/{team_id}/agents/sync")
async def sync_agents(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> list[AgentOut]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    return [agent_out(a) for a in await svc.teams.sync_agents(team_id)]


@router.delete("/teams/{team_id}/agents/{agent_id}")
async def remove_agent(
    team_id: UUID, agent_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    await svc.teams.remove_agent(team_id, agent_id, actor=p.uid)
    return {"ok": True}


class TeamChannelsOut(TypedDict):
    """团队的通知往哪些渠道发。"""

    wecom: bool
    dingtalk: bool
    email_digest: bool


@router.get("/teams/{team_id}/channels")
async def team_channels(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamChannelsOut:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    c = await svc.inbox.team_channels(team_id)
    return {"wecom": c.wecom, "dingtalk": c.dingtalk, "email_digest": c.email_digest}


@router.put("/teams/{team_id}/channels")
async def set_team_channels(
    team_id: UUID, body: ChannelsIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TeamChannelsOut:
    await access.require(p, Action.TEAM_CONFIG, team_id)
    c = await svc.inbox.set_team_channels(
        team_id, wecom=body.wecom, dingtalk=body.dingtalk, email_digest=body.email_digest
    )
    return {"wecom": c.wecom, "dingtalk": c.dingtalk, "email_digest": c.email_digest}


class TemplateIn(BaseModel):
    name: str | None = None
    market_template_id: UUID | None = None


class TemplatePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    icon: str | None = None
    archived: bool | None = None


class DraftIn(BaseModel):
    structure: dict[str, Any]
    rev: int


class PublishIn(BaseModel):
    note: str | None = None


class TemplatePublishIn(PublishIn):
    """rev 是用户看着的那一版草稿：和现在的不一样就不发布。"""

    rev: int | None = None


async def _template_team(svc: Services, template_id: UUID) -> UUID:
    return (await svc.templates.get(template_id)).team_uuid


class TemplateSummary(TypedDict):
    """卡片上的概要：按最新发布版，没发布过的按草稿。"""

    steps: list[str]
    has_form: bool
    projects: list[str]


class TemplateCardOut(TemplateOut):
    summary: TemplateSummary


@router.get("/teams/{team_id}/templates")
async def list_templates(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep, archived: bool = False
) -> list[TemplateCardOut]:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    rows = await svc.templates.of_team(team_id, include_archived=archived)
    ids = [t.uuid for t in rows]
    used = await svc.projects.projects_using(ids)
    shown: dict[UUID, TemplateVersion | TemplateDraft] = {
        **await svc.templates.latest_published_many(ids)
    }
    shown.update(await svc.templates.drafts([i for i in ids if i not in shown]))
    out: list[TemplateCardOut] = []
    for row in rows:
        s = shown[row.uuid].structure if row.uuid in shown else {}
        nodes = s.get("nodes") or {}
        out.append(
            {
                **template_out(row),
                "summary": {
                    "steps": [nodes[n]["name"] for n in FlowStructure(s).node_ids() if n in nodes],
                    "has_form": bool((s.get("form") or {}).get("fields")),
                    "projects": used.get(row.uuid, []),
                },
            }
        )
    return out


@router.post("/teams/{team_id}/templates", status_code=201)
async def create_template(
    team_id: UUID, body: TemplateIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TemplateOut:
    await access.require(p, Action.FLOW_CONFIG, team_id)
    await svc.teams.get(team_id)
    if body.market_template_id:
        t = await svc.templates.copy_from_market(team_id, body.market_template_id, actor=p.uid)
    else:
        t = await svc.templates.create_blank(team_id, body.name or "", actor=p.uid)
    return template_out(t, await svc.templates.draft(t.uuid))


@router.get("/templates/{template_id}")
async def get_template(
    template_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TemplateOut:
    t = await svc.templates.get(template_id)
    await access.require(p, Action.PROCESS_VIEW, t.team_uuid)
    latest = await svc.templates.latest_published(t.uuid)
    return template_out(
        t,
        await svc.templates.draft(t.uuid),
        await svc.templates.versions(t.uuid),
        published=latest.structure if latest else None,
    )


@router.patch("/templates/{template_id}")
async def update_template(
    template_id: UUID, body: TemplatePatch, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TemplateOut:
    await access.require(p, Action.FLOW_CONFIG, await _template_team(svc, template_id))
    return template_out(
        await svc.templates.update(template_id, body.model_dump(exclude_none=True), actor=p.uid)
    )


class DraftSavedOut(TypedDict):
    structure: StructureOut
    rev: int
    errors: list[Issue]
    warnings: list[Issue]


@router.put("/templates/{template_id}/draft")
async def save_draft(
    template_id: UUID, body: DraftIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> DraftSavedOut:
    await access.require(p, Action.FLOW_CONFIG, await _template_team(svc, template_id))
    d = await svc.templates.save_draft(template_id, body.structure, rev=body.rev, actor=p.uid)
    errors, warnings = await svc.templates.validate(template_id)
    return {
        "structure": structure_out(d.structure),
        "rev": d.rev,
        "errors": errors,
        "warnings": warnings,
    }


class ValidationOut(TypedDict):
    errors: list[Issue]
    warnings: list[Issue]


@router.post("/templates/{template_id}/validate")
async def validate_template(
    template_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ValidationOut:
    await access.require(p, Action.PROCESS_VIEW, await _template_team(svc, template_id))
    errors, warnings = await svc.templates.validate(template_id)
    return {"errors": errors, "warnings": warnings}


class TemplatePublishedOut(TypedDict):
    id: str
    version_no: int


@router.post("/templates/{template_id}/publish", status_code=201)
async def publish_template(
    template_id: UUID, body: TemplatePublishIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TemplatePublishedOut:
    await access.require(p, Action.FLOW_CONFIG, await _template_team(svc, template_id))
    v = await svc.templates.publish(template_id, body.note, actor=p.uid, rev=body.rev)
    return {"id": str(v.uuid), "version_no": v.version_no}


class TemplateVersionOut(TypedDict):
    id: str
    version_no: int
    structure: StructureOut
    note: str | None


@router.get("/templates/{template_id}/versions/{version_no}")
async def get_version(
    template_id: UUID, version_no: int, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> TemplateVersionOut:
    await access.require(p, Action.PROCESS_VIEW, await _template_team(svc, template_id))
    for v in await svc.templates.versions(template_id):
        if v.version_no == version_no:
            return {
                "id": str(v.uuid),
                "version_no": v.version_no,
                "structure": structure_out(v.structure),
                "note": v.note,
            }
    raise Conflict("VERSION_NOT_FOUND", t("template.noVersion"))


class MarketIn(BaseModel):
    name: str
    category: Category


class MarketDraftIn(BaseModel):
    structure: dict[str, Any] | None = None
    name: str | None = None
    category: Category | None = None
    description: str | None = None
    who: str | None = None
    icon: str | None = None
    color: str | None = None


class ListedIn(BaseModel):
    listed: bool


class MarketListingOut(TypedDict):
    maintainer: bool
    items: list[MarketOut]


@router.get("/market")
async def market_listing(
    p: PrincipalDep, access: AccessDep, svc: ServicesDep, category: str | None = None
) -> MarketListingOut:
    maintainer = access.market_level(p) is MarketLevel.MAINTAIN
    rows = await svc.market.listing(category, maintainer=maintainer)
    stats = await svc.market.stats([t.uuid for t in rows]) if maintainer else {}
    return {
        "maintainer": maintainer,
        "items": [market_out(t, maintainer=False, stats=stats.get(t.uuid)) for t in rows],
    }


@router.get("/market/{template_id}")
async def market_detail(
    template_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> MarketOut:
    maintainer = access.market_level(p) is MarketLevel.MAINTAIN
    t, latest = await svc.market.detail(template_id, maintainer=maintainer)
    stats = await svc.market.stats([t.uuid]) if maintainer else {}
    return market_out(t, latest, maintainer=maintainer, stats=stats.get(t.uuid))


@router.post("/market", status_code=201)
async def market_create(
    body: MarketIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> MarketOut:
    access.require_market(p)
    return market_out(
        await svc.market.create(body.name, body.category, actor=p.uid), maintainer=True
    )


class MarketDraftSavedOut(MarketOut):
    errors: list[Issue]
    warnings: list[Issue]


@router.put("/market/{template_id}/draft")
async def market_save(
    template_id: UUID, body: MarketDraftIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> MarketDraftSavedOut:
    access.require_market(p)
    meta = body.model_dump(exclude_none=True, exclude={"structure"})
    t = await svc.market.save_draft(template_id, body.structure, meta, actor=p.uid)
    errors, warnings = FlowStructure(t.draft).validate()
    return {**market_out(t, maintainer=True), "errors": errors, "warnings": warnings}


class MarketPublishedOut(TypedDict):
    id: str
    version: int


@router.post("/market/{template_id}/publish", status_code=201)
async def market_publish(
    template_id: UUID, body: PublishIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> MarketPublishedOut:
    access.require_market(p)
    v = await svc.market.publish(template_id, body.note, actor=p.uid)
    return {"id": str(v.uuid), "version": v.version}


@router.post("/market/{template_id}/listing")
async def market_listed(
    template_id: UUID, body: ListedIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> MarketOut:
    access.require_market(p)
    return market_out(
        await svc.market.set_listed(template_id, body.listed, actor=p.uid), maintainer=True
    )


class ProjectIn(BaseModel):
    name: str
    description: str | None = None


class ProjectPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    archived: bool | None = None


class BindTemplateIn(BaseModel):
    template_id: UUID


class AssignIn(BaseModel):
    members: list[UUID] = Field(default_factory=list)
    agent: UUID | None = None


class AssignPatch(BaseModel):
    members: list[UUID] | None = None
    agent: UUID | None = None


class ProjectRow(ProjectOut):
    running: int
    todos: int


@router.get("/teams/{team_id}/projects")
async def list_projects(
    team_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep, archived: bool = False
) -> list[ProjectRow]:
    await access.require(p, Action.PROCESS_VIEW, team_id)
    rows = await svc.projects.of_team(team_id, include_archived=archived)
    ids = [pr.uuid for pr in rows]
    running = await svc.process.running_counts(ids)
    waiting = await svc.process.waiting_counts(p.uid, ids)
    return [
        {
            **project_out(pr),
            "running": sum(running[pr.uuid].values()),
            "todos": waiting.get(pr.uuid, 0),
        }
        for pr in rows
    ]


@router.post("/teams/{team_id}/projects", status_code=201)
async def create_project(
    team_id: UUID, body: ProjectIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProjectOut:
    await access.require(p, Action.FLOW_CONFIG, team_id)
    return project_out(await svc.projects.create(team_id, body.name, body.description, actor=p.uid))


class RoleAssignmentOut(TypedDict):
    members: list[str]
    agent: str | None


class MissingRole(TypedDict):
    role: str
    what: MissingWhat


class BindingOut(TypedDict):
    """项目绑定的一个模板：最新发布版、角色分配、配齐了没有。"""

    template: TemplateOut
    version_no: int
    structure: StructureOut | None
    roles_of_template: dict[str, str]
    exec_roles: list[str]
    assignments: dict[str, RoleAssignmentOut]
    ready: bool
    missing: list[MissingRole]
    running: int


class ProjectDetailOut(ProjectOut):
    bindings: list[BindingOut]


@router.get("/projects/{project_id}")
async def get_project(
    project_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProjectDetailOut:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.PROCESS_VIEW, pr.team_uuid)
    running = (await svc.process.running_counts([pr.uuid]))[pr.uuid]
    bindings: list[BindingOut] = []
    for b in await svc.projects.bound(pr.uuid):
        v = b.version
        roles: dict[str, RoleAssignmentOut] = {
            key: {
                "members": [str(u) for u in a.members],
                "agent": str(a.agent) if a.agent else None,
            }
            for key, a in b.roles.items()
        }
        bindings.append(
            {
                "template": template_out(b.template),
                "version_no": v.version_no if v else 0,
                "structure": structure_out(v.structure) if v else None,
                "roles_of_template": (v.structure.get("roles") if v else {}) or {},
                "exec_roles": FlowStructure(v.structure).exec_roles() if v else [],
                "assignments": roles,
                "ready": b.readiness.ok,
                "missing": [{"role": k, "what": w} for k, w in b.readiness.missing],
                "running": running.get(b.template.uuid, 0),
            }
        )
    return {**project_out(pr), "bindings": bindings}


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: UUID, body: ProjectPatch, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProjectOut:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.FLOW_CONFIG, pr.team_uuid)
    return project_out(
        await svc.projects.update(pr.uuid, body.model_dump(exclude_none=True), actor=p.uid)
    )


@router.post("/projects/{project_id}/templates", status_code=201)
async def bind_template(
    project_id: UUID, body: BindTemplateIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.FLOW_CONFIG, pr.team_uuid)
    await svc.projects.bind(pr.uuid, body.template_id, actor=p.uid)
    return {"ok": True}


@router.delete("/projects/{project_id}/templates/{template_id}")
async def unbind_template(
    project_id: UUID, template_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.FLOW_CONFIG, pr.team_uuid)
    running = (await svc.process.running_counts([pr.uuid]))[pr.uuid].get(template_id, 0)
    if running:
        raise Conflict("TEMPLATE_IN_USE", t("project.templateInUse", count=running))
    await svc.projects.unbind(pr.uuid, template_id, actor=p.uid)
    return {"ok": True}


class RoleAssignedOut(TypedDict):
    ok: bool
    warnings: list[str]


@router.put("/projects/{project_id}/templates/{template_id}/roles/{role_key}")
async def assign_role(
    project_id: UUID,
    template_id: UUID,
    role_key: str,
    body: AssignIn,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> RoleAssignedOut:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.FLOW_CONFIG, pr.team_uuid)
    change = RoleChange(body.members, body.agent)
    warnings = await svc.projects.assign(pr.uuid, template_id, role_key, change, actor=p.uid)
    return {"ok": True, "warnings": warnings}


@router.patch("/projects/{project_id}/templates/{template_id}/roles/{role_key}")
async def reassign_role(
    project_id: UUID,
    template_id: UUID,
    role_key: str,
    body: AssignPatch,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> RoleAssignedOut:
    """只改请求里给了的那一样：只给 members 就不动数字员工，只给 agent 就不动成员。"""
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.FLOW_CONFIG, pr.team_uuid)
    change = RoleChange(body.members, body.agent, keep_agent="agent" not in body.model_fields_set)
    warnings = await svc.projects.assign(pr.uuid, template_id, role_key, change, actor=p.uid)
    return {"ok": True, "warnings": warnings}


@router.get("/projects/{project_id}/launchable")
async def launchable(
    project_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> list[TemplateOut]:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.PROCESS_VIEW, pr.team_uuid)
    return [template_out(b.template) for b in await svc.projects.launchable(pr.uuid)]
