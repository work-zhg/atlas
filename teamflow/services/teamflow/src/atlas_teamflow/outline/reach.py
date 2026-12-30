from __future__ import annotations

import re
from collections.abc import Collection
from typing import Literal
from uuid import UUID

from atlas_base import said
from atlas_ucclient import Level

from ..access import AccessControl, Action, ActionPolicy, Principal, VisibleTeams
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..projects.models import Project
from ..projects.service import ProjectService
from ..teams.models import Team
from ..teams.service import TeamService
from ..templates.models import FlowTemplate
from ..templates.service import TemplateService

__all__ = ["Ability", "Reach"]

type Ability = Literal["configure", "start"]

_ABILITIES: dict[Ability, Action] = {
    "configure": Action.FLOW_CONFIG,
    "start": Action.PROCESS_RUN,
}
_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)


def _uuid_in(ref: str) -> UUID | None:
    found = _ID.findall(ref)
    return UUID(found[-1]) if found else None


class Reach:
    def __init__(
        self,
        who: Principal,
        access: AccessControl,
        teams: TeamService,
        templates: TemplateService,
        projects: ProjectService,
    ) -> None:
        self.who = who
        self._access = access
        self._teams = teams
        self._templates = templates
        self._projects = projects
        self._visible: VisibleTeams | None = None

    async def visible(self) -> VisibleTeams:
        if self.who.delegated:
            raise Forbidden("PEOPLE_ONLY", t("outline.peopleOnly"))
        if self._visible is None:
            await self._access.require(self.who, Action.PROCESS_VIEW)
            self._visible = await self._access.visible_teams(self.who)
        return self._visible

    async def _sees(self, team_uuid: UUID) -> bool:
        only = (await self.visible()).only
        return only is None or team_uuid in only

    async def abilities(self, team_uuids: Collection[UUID]) -> dict[UUID, list[Ability]]:
        visible = await self.visible()
        return {team: self._can(visible.level(team)) for team in team_uuids}

    def _can(self, level: Level) -> list[Ability]:
        out: list[Ability] = []
        for ability, action in _ABILITIES.items():
            operation, least = ActionPolicy.rule(action)
            if self.who.has(operation) and (least is None or level >= least):
                out.append(ability)
        return out

    async def require(self, action: Action, team_uuid: UUID) -> None:
        await self.visible()
        try:
            await self._access.require(self.who, action, team_uuid)
        except Forbidden as exc:
            owners = await self.admins([team_uuid])
            raise Forbidden(
                exc.code, t("outline.askAdmin", reason=said(exc), admins=owners[team_uuid])
            ) from exc

    async def admins(self, team_uuids: Collection[UUID]) -> dict[UUID, list[str]]:
        owners = await self._teams.owners(team_uuids)
        return {team: [person["name"] for person in people] for team, people in owners.items()}

    async def team(self, name: str) -> Team:
        await self.visible()
        given = _uuid_in(name)
        team = (
            (await self._teams.get_many([given])).get(given)
            if given
            else await self._teams.named(name)
        )
        if team is None or not await self._sees(team.uuid):
            raise NotFound("TEAM_NOT_FOUND", t("outline.noTeam", team=name))
        return team

    async def template(self, ref: str) -> FlowTemplate:
        await self.visible()
        given = _uuid_in(ref)
        template = (
            (await self._templates.get_many([given])).get(given)
            if given
            else await self._templates.named(ref)
        )
        if template is None or not await self._sees(template.team_uuid):
            raise NotFound("TEMPLATE_NOT_FOUND", t("outline.noTemplate", template=ref))
        return template

    async def project(self, ref: str, team: Team | None = None) -> Project:
        found = await self.projects(ref, team.uuid if team else None)
        if not found:
            raise NotFound("PROJECT_NOT_FOUND", t("outline.noProject", project=ref))
        if len(found) > 1:
            teams = await self._teams.get_many([p.team_uuid for p in found])
            raise Invalid(
                "OUTLINE_UNCLEAR",
                t(
                    "outline.manyProjects",
                    project=ref,
                    teams=[teams[p.team_uuid].name for p in found],
                ),
            )
        return found[0]

    async def projects(self, ref: str, team_uuid: UUID | None = None) -> list[Project]:
        only = (await self.visible()).only
        if team_uuid is not None:
            only = {team_uuid} if only is None else only & {team_uuid}
        given = _uuid_in(ref)
        if given is None:
            return await self._projects.named(only, ref)
        found = await self._projects.get_many([given])
        return [p for p in found.values() if only is None or p.team_uuid in only]
