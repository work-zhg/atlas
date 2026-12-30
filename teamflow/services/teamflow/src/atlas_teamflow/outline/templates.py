from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Action
from ..db.locks import one_at_a_time
from ..errors import Invalid, NotFound
from ..i18n import t
from ..market.models import MarketTemplate
from ..market.service import MarketService
from ..projects.models import Project
from ..projects.service import MissingWhat, ProjectService, Readiness
from ..structure import FlowStructure
from ..teams.models import Team
from ..teams.service import TeamService
from ..templates.models import FlowTemplate, TemplateDraft
from ..templates.service import TemplateService
from .links import Links
from .outline import Outline
from .reach import Ability, Reach
from .shapes import ContentOut, OutlineEdit, ProblemOut

__all__ = [
    "MissingRoleOut",
    "TemplateChangedOut",
    "TemplateCreatedOut",
    "TemplateOutlineOut",
    "TemplateOutlines",
    "TemplateReleasedOut",
    "missing_out",
]

type NotSaved = Literal["draft_changed"]
type NotPublished = Literal["draft_changed", "has_errors"]


class MissingRoleOut(TypedDict):
    role: str
    needs: MissingWhat


class ProjectImpactOut(TypedDict):
    """用着这个模板的一个项目。missing 是按草稿发布以后，它还要配哪些角色。"""

    project: str
    missing: list[MissingRoleOut]
    link: str | None


class TemplateOutlineOut(ContentOut):
    """一份流程模板的草稿。rev 是草稿第几版，改和发布时要带上。"""

    name: str
    team: str
    description: str | None
    can: list[Ability]
    rev: int
    version_no: int
    unpublished_changes: bool
    problems: list[ProblemOut]
    projects: list[ProjectImpactOut]
    link: str | None


class TemplateCreatedOut(TemplateOutlineOut):
    """already 表示这段对话里已经建过，返回的是原来那一份。"""

    already: bool


class TemplateChangedOut(TemplateOutlineOut):
    """没有保存时 reason 写原因，内容是最新的草稿。"""

    saved: bool
    reason: NotRequired[NotSaved]
    removed_steps: NotRequired[list[str]]
    removed_roles: NotRequired[list[str]]


class TemplateReleasedOut(TemplateOutlineOut):
    """already 表示内容和已发布的那一版一样，没有再发一版。"""

    published: bool
    already: NotRequired[bool]
    reason: NotRequired[NotPublished]


def missing_out(readiness: Readiness, roles: dict[str, str]) -> list[MissingRoleOut]:
    return [{"role": roles.get(key, key), "needs": what} for key, what in readiness.missing]


class TemplateOutlines:
    def __init__(
        self,
        session: AsyncSession,
        reach: Reach,
        links: Links,
        teams: TeamService,
        templates: TemplateService,
        projects: ProjectService,
        market: MarketService,
    ) -> None:
        self._session = session
        self._reach = reach
        self._links = links
        self._teams = teams
        self._templates = templates
        self._projects = projects
        self._market = market

    async def read(self, ref: str) -> TemplateOutlineOut:
        template = await self._reach.template(ref)
        return await self._shown(template, await self._templates.draft(template.uuid))

    async def create(
        self,
        team_name: str,
        name: str | None,
        edit: OutlineEdit,
        *,
        description: str | None = None,
        from_market: str | None = None,
        thread: str | None = None,
    ) -> TemplateCreatedOut:
        team = await self._reach.team(team_name)
        await self._reach.require(Action.FLOW_CONFIG, team.uuid)
        source = await self._on_market(from_market, edit) if from_market else None
        if not name and source is None:
            raise Invalid("VALIDATION_FAILED", t("template.badName"))
        if thread:
            await one_at_a_time(self._session, f"teamflow.outline:{thread}")
            if made := await self._made_here(team, thread, name, source):
                draft = await self._templates.draft(made.uuid)
                return {**await self._shown(made, draft), "already": True}
        if source is not None:
            template = await self._templates.copy_from_market(
                team.uuid, source.uuid, actor=self._reach.who.uid, name=name, source_thread=thread
            )
        else:
            template = await self._templates.create_blank(
                team.uuid,
                name or "",
                actor=self._reach.who.uid,
                description=description,
                structure=_first_draft(edit),
                source_thread=thread,
            )
        draft = await self._templates.draft(template.uuid)
        return {**await self._shown(template, draft), "already": False}

    async def _on_market(self, name: str, edit: OutlineEdit) -> MarketTemplate:
        if edit.steps or edit.fields:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.copyFirst"))
        for listed in await self._market.listing():
            if listed.name == name.strip():
                return listed
        raise NotFound("MARKET_TEMPLATE_NOT_FOUND", t("outline.noMarket", template=name))

    async def _made_here(
        self, team: Team, thread: str, name: str | None, source: MarketTemplate | None
    ) -> FlowTemplate | None:
        for made in await self._templates.from_thread(team.uuid, thread):
            if name:
                if made.name == name.strip():
                    return made
            elif source is not None and made.origin_market_uuid == source.uuid:
                return made
        return None

    async def update(
        self,
        ref: str,
        rev: int,
        edit: OutlineEdit,
        *,
        name: str | None = None,
        description: str | None = None,
    ) -> TemplateChangedOut:
        template = await self._reach.template(ref)
        await self._reach.require(Action.FLOW_CONFIG, template.team_uuid)
        draft = await self._templates.locked_draft(template.uuid)
        if draft.rev != rev:
            shown = await self._shown(template, draft)
            return {**shown, "saved": False, "reason": "draft_changed"}
        latest = await self._templates.latest_published(template.uuid)
        outline = Outline(
            draft.structure,
            published=latest.structure if latest else None,
            roles_given=await self._projects.roles_given(template.uuid),
        )
        applied = outline.apply(edit)
        actor = self._reach.who.uid
        if outline.structure != draft.structure:
            draft = await self._templates.save_draft(
                template.uuid, outline.structure, rev=rev, actor=actor
            )
        meta = {"name": name, "description": description}
        if given := {key: value for key, value in meta.items() if value}:
            template = await self._templates.update(template.uuid, given, actor=actor)
        return {**await self._shown(template, draft), "saved": True, **applied}

    async def publish(self, ref: str, rev: int, note: str | None) -> TemplateReleasedOut:
        template = await self._reach.template(ref)
        await self._reach.require(Action.FLOW_CONFIG, template.team_uuid)
        draft = await self._templates.locked_draft(template.uuid)
        if draft.rev != rev:
            shown = await self._shown(template, draft)
            return {**shown, "published": False, "reason": "draft_changed"}
        errors, _ = FlowStructure(draft.structure).validate()
        if errors:
            shown = await self._shown(template, draft)
            return {**shown, "published": False, "reason": "has_errors"}
        latest = await self._templates.latest_published(template.uuid)
        already = latest is not None and latest.structure == draft.structure
        if not already:
            await self._templates.publish(template.uuid, note, actor=self._reach.who.uid, rev=rev)
        return {**await self._shown(template, draft), "published": True, "already": already}

    async def _shown(self, template: FlowTemplate, draft: TemplateDraft) -> TemplateOutlineOut:
        outline = Outline(draft.structure)
        latest = await self._templates.latest_published(template.uuid)
        impact = await self._projects.impact(template, draft.structure)
        team = await self._teams.get(template.team_uuid)
        abilities = await self._reach.abilities([team.uuid])
        return {
            "name": template.name,
            "team": team.name,
            "description": template.description,
            "can": abilities[team.uuid],
            "rev": draft.rev,
            "version_no": template.latest_version_no,
            "unpublished_changes": latest is None or latest.structure != draft.structure,
            **outline.content(),
            "problems": outline.problems(),
            "projects": [self._impact_out(p, ready, draft.structure) for p, ready in impact],
            "link": self._links.template(template.uuid),
        }

    def _impact_out(
        self, project: Project, readiness: Readiness, structure: dict[str, Any]
    ) -> ProjectImpactOut:
        return {
            "project": project.name,
            "missing": missing_out(readiness, structure.get("roles") or {}),
            "link": self._links.staffing(project.uuid),
        }


def _first_draft(edit: OutlineEdit) -> dict[str, Any]:
    outline = Outline(None if edit.steps else FlowStructure.blank().raw)
    outline.apply(edit)
    return outline.structure
