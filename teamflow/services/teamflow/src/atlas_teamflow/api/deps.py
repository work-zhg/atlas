from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from atlas_notices import Notices
from atlas_tenancy import TenantScope
from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Action, PeopleDirectory, Principal
from ..agentplatform import AgentPlatform
from ..collab.atlas import AtlasSessions
from ..collab.service import NodeCollab
from ..db.session import get_sessionmaker
from ..inbox.service import InboxService
from ..market.service import MarketService
from ..outbound import use_identity
from ..process.service import ProcessService
from ..projects.service import ProjectService
from ..space.atlas import AtlasWorkspaces
from ..space.service import FlowSpaces
from ..teams.agents import AgentDirectory
from ..teams.members import TeamMembers
from ..teams.service import TeamService
from ..templates.service import TemplateService
from ..usercenter import UserCenter

__all__ = [
    "AccessDep",
    "Limit",
    "Offset",
    "PeopleDep",
    "PrincipalDep",
    "Services",
    "ServicesDep",
    "SessionDep",
    "build_services",
    "require",
]


Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


async def _session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


SessionDep = Annotated[AsyncSession, Depends(_session, scope="function")]


def _access(request: Request) -> AccessControl:
    return request.app.state.access


def _people(request: Request) -> PeopleDirectory:
    return request.app.state.people


AccessDep = Annotated[AccessControl, Depends(_access)]
PeopleDep = Annotated[PeopleDirectory, Depends(_people)]


async def current_principal(request: Request, access: AccessDep) -> Principal:
    p = await access.principal(request.headers)
    TenantScope.bind(p.tenant)
    use_identity(p.uid)
    return p


PrincipalDep = Annotated[Principal, Depends(current_principal)]


@dataclass
class Services:
    session: AsyncSession
    teams: TeamService
    templates: TemplateService
    market: MarketService
    projects: ProjectService
    spaces: FlowSpaces
    process: ProcessService
    collab: NodeCollab
    inbox: InboxService


def build_services(
    session: AsyncSession, uc: UserCenter, atlas: AgentPlatform, notices: Notices
) -> Services:
    teams = TeamService(session, TeamMembers(uc), AgentDirectory(atlas), notices)
    market = MarketService(session)
    templates = TemplateService(session, market)
    projects = ProjectService(session, teams, templates)
    spaces = FlowSpaces(session, AtlasWorkspaces(atlas))
    process = ProcessService(session, projects, templates, spaces, notices)
    collab = NodeCollab(session, process, AtlasSessions(atlas), notices)
    process.bind_work(collab)
    return Services(
        session=session,
        teams=teams,
        templates=templates,
        market=market,
        projects=projects,
        spaces=spaces,
        process=process,
        collab=collab,
        inbox=InboxService(session, process),
    )


def _services(request: Request, session: SessionDep, _: PrincipalDep) -> Services:
    state = request.app.state
    return build_services(session, state.uc, state.atlas, state.notices)


ServicesDep = Annotated[Services, Depends(_services)]


async def require(
    access: AccessControl, p: Principal, action: Action, team_uuid: UUID | None = None
) -> None:
    await access.require(p, action, team_uuid)
