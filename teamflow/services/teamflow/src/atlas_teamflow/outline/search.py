from __future__ import annotations

from typing import Any, NotRequired, TypedDict
from uuid import UUID

from ..market.models import Category, MarketTemplate
from ..market.service import MarketService
from ..projects.models import Project
from ..projects.service import ProjectService
from ..structure import FlowStructure
from ..teams.models import Team
from ..teams.service import TeamService
from ..templates.models import FlowTemplate
from ..templates.service import TemplateService
from .links import Links
from .reach import Ability, Reach

__all__ = ["OutlineSearch", "SearchOut"]

_MOST = 20


class TeamFoundOut(TypedDict):
    """一个团队：能在里面做什么，管理员是谁。"""

    name: str
    description: str | None
    can: list[Ability]
    admins: list[str]
    link: str | None


class TemplateFoundOut(TypedDict):
    """一份流程模板。version_no 是最新发布的版本，0 是还没发布过。"""

    name: str
    team: str
    description: str | None
    version_no: int
    steps: list[str]
    projects: list[str]
    link: str | None


class ProjectFoundOut(TypedDict):
    name: str
    team: str
    description: str | None
    templates: list[str]
    link: str | None


class MarketFoundOut(TypedDict):
    name: str
    category: str
    description: str
    who: str | None


class SearchOut(TypedDict):
    """查找的结果。more 里是没列全的类别，换更具体的关键词再找。"""

    teams: list[TeamFoundOut]
    templates: list[TemplateFoundOut]
    projects: list[ProjectFoundOut]
    market: list[MarketFoundOut]
    more: NotRequired[list[str]]


class OutlineSearch:
    def __init__(
        self,
        reach: Reach,
        links: Links,
        teams: TeamService,
        templates: TemplateService,
        projects: ProjectService,
        market: MarketService,
    ) -> None:
        self._reach = reach
        self._links = links
        self._teams = teams
        self._templates = templates
        self._projects = projects
        self._market = market

    async def search(self, q: str | None) -> SearchOut:
        words = (q or "").split()
        only = (await self._reach.visible()).only
        teams, total = await self._teams.page(only, limit=_MOST)
        nothing = not words or (only is not None and not only)
        templates = [] if nothing else await self._templates.find(only, words, limit=_MOST + 1)
        projects = [] if nothing else await self._projects.find(only, words, limit=_MOST + 1)
        market = [m for m in await self._market.listing() if _matches(m, words)] if words else []
        full = {
            "teams": total > _MOST,
            "templates": len(templates) > _MOST,
            "projects": len(projects) > _MOST,
            "market": len(market) > _MOST,
        }
        templates, projects = templates[:_MOST], projects[:_MOST]
        known = {team.uuid: team for team in teams}
        needed = {row.team_uuid for row in templates} | {row.team_uuid for row in projects}
        known |= await self._teams.get_many(needed - known.keys())
        out: SearchOut = {
            "teams": await self._teams_out(list(known.values())),
            "templates": await self._templates_out(templates, known),
            "projects": await self._projects_out(projects, known),
            "market": [_market_out(m) for m in market[:_MOST]],
        }
        if more := [kind for kind, cut in full.items() if cut]:
            out["more"] = more
        return out

    async def _teams_out(self, teams: list[Team]) -> list[TeamFoundOut]:
        ids = [team.uuid for team in teams]
        admins = await self._reach.admins(ids)
        abilities = await self._reach.abilities(ids)
        return [
            {
                "name": team.name,
                "description": team.description,
                "can": abilities[team.uuid],
                "admins": admins.get(team.uuid, []),
                "link": self._links.team(team.uuid),
            }
            for team in teams
        ]

    async def _templates_out(
        self, rows: list[FlowTemplate], teams: dict[UUID, Team]
    ) -> list[TemplateFoundOut]:
        ids = [row.uuid for row in rows]
        drafts = await self._templates.drafts(ids)
        used = await self._projects.projects_using(ids)
        return [
            {
                "name": row.name,
                "team": teams[row.team_uuid].name,
                "description": row.description,
                "version_no": row.latest_version_no,
                "steps": _step_names(drafts[row.uuid].structure) if row.uuid in drafts else [],
                "projects": used.get(row.uuid, []),
                "link": self._links.template(row.uuid),
            }
            for row in rows
        ]

    async def _projects_out(
        self, rows: list[Project], teams: dict[UUID, Team]
    ) -> list[ProjectFoundOut]:
        used = await self._projects.templates_used([row.uuid for row in rows])
        names = await self._templates.get_many({t for ids in used.values() for t in ids})
        return [
            {
                "name": row.name,
                "team": teams[row.team_uuid].name,
                "description": row.description,
                "templates": [names[i].name for i in used[row.uuid] if i in names],
                "link": self._links.project(row.uuid),
            }
            for row in rows
        ]


def _matches(m: MarketTemplate, words: list[str]) -> bool:
    text = " ".join([m.name, m.description, m.who or ""]).casefold()
    return any(word.casefold() in text for word in words)


def _market_out(m: MarketTemplate) -> MarketFoundOut:
    return {
        "name": m.name,
        "category": Category.parse(m.category).label,
        "description": m.description,
        "who": m.who,
    }


def _step_names(structure: dict[str, Any]) -> list[str]:
    nodes = structure.get("nodes") or {}
    return [nodes[i]["name"] for i in FlowStructure(structure).node_ids() if i in nodes]
