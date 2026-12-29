from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller, Level
from ..content import Tree
from ..db.session import get_session
from ..errors import Forbidden, NotFound, Unauthorized
from ..i18n import t
from ..projects import Project, ProjectService
from ..repo import TreeEntry
from ..wiring import Wiki

__all__ = [
    "CallerDep",
    "CommitQ",
    "EditableDep",
    "OpenedDep",
    "OwnedDep",
    "PathQ",
    "PushedDep",
    "SessionDep",
    "Target",
    "WikiDep",
    "entry_of",
]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
PathQ = Annotated[str, Query(min_length=1, max_length=1000)]
CommitQ = Annotated[str | None, Query(max_length=64, pattern=r"^[0-9a-f]{7,64}$")]


def _wiki(request: Request) -> Wiki:
    return request.app.state.wiki


WikiDep = Annotated[Wiki, Depends(_wiki)]


async def caller(request: Request, wiki: WikiDep) -> Caller:
    c = await wiki.access.caller(request.headers)
    TenantScope.bind(c.tenant_uuid)
    return c


CallerDep = Annotated[Caller, Depends(caller)]


@dataclass(frozen=True)
class Target:
    caller: Caller
    projects: ProjectService
    project: Project
    level: Level

    @property
    def id(self) -> UUID:
        return self.project.project_uuid


async def opened(project_id: UUID, c: CallerDep, wiki: WikiDep, session: SessionDep) -> Target:
    projects = wiki.projects(session)
    project, level = await projects.opened(c, project_id)
    return Target(c, projects, project, level)


OpenedDep = Annotated[Target, Depends(opened)]


async def owned(project_id: UUID, c: CallerDep, wiki: WikiDep, session: SessionDep) -> Target:
    projects = wiki.projects(session)
    return Target(c, projects, await projects.owned(c, project_id), Level.OWNER)


OwnedDep = Annotated[Target, Depends(owned)]


async def editable(target: OpenedDep, wiki: WikiDep) -> Target:
    level = await wiki.access.require_edit(target.caller, target.project)
    return Target(target.caller, target.projects, target.project, level)


EditableDep = Annotated[Target, Depends(editable)]


async def pushed(request: Request, wiki: WikiDep) -> UUID:
    if request.headers.get("x-caller-app") != wiki.settings.coderepo_caller:
        raise Forbidden("INTERNAL_ONLY", t("access.codeRepoOnly"))
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized("NOT_LOGGED_IN", t("access.tenantRequired"))
    TenantScope.bind(tenant)
    return tenant


PushedDep = Annotated[UUID, Depends(pushed)]


def entry_of(tree: Tree, path: str) -> TreeEntry:
    entry = tree.find(path)
    if entry is None:
        raise NotFound("FILE_NOT_FOUND", t("file.missing"))
    return entry
