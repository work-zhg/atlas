from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from atlas_lifecycle import Background
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller, VisibleProjects
from ..projects import ProjectRepository
from .model import Hit, ProjectFigures, ProjectHit, SearchQuery
from .repository import DocumentRepository, IndexRepository
from .tokenizer import Tokenizer
from .updater import IndexUpdater

__all__ = ["SearchService"]

PROJECTS = 5


class SearchService:
    def __init__(
        self,
        session: AsyncSession,
        access: AccessControl,
        updater: IndexUpdater,
        background: Background,
    ) -> None:
        self.session = session
        self._access = access
        self._updater = updater
        self._background = background

    async def search(
        self,
        caller: Caller,
        q: str,
        *,
        project: UUID | None = None,
        agent_uid: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[Hit], int]:
        visible = await self._access.visible(caller, agent_uid=agent_uid)
        words = Tokenizer.query(q)
        if not words:
            return [], 0
        return await DocumentRepository(self.session).find(
            SearchQuery(words, visible, project), offset=offset, limit=limit
        )

    async def projects(
        self, caller: Caller, q: str, *, agent_uid: str | None = None, limit: int = PROJECTS
    ) -> tuple[list[ProjectHit], VisibleProjects]:
        visible = await self._access.visible(caller, agent_uid=agent_uid)
        rows, _ = await ProjectRepository(self.session).page(
            visible, caller.creator(agent_uid), q=q, limit=limit
        )
        return (
            [ProjectHit(p.project_uuid, p.name, p.description) for p in rows if p.ready],
            visible,
        )

    async def figures(self, projects: Collection[UUID]) -> dict[UUID, ProjectFigures]:
        return await IndexRepository(self.session).facts(projects)

    async def want(self, project: UUID, commit: str) -> None:
        await IndexRepository(self.session).want(project, commit)

    def update_soon(self, project: UUID) -> None:
        self._background.spawn(self._updater.run(project), name="更新搜索")

    async def without(self, project: UUID, words: Collection[str]) -> dict[str, str]:
        return await DocumentRepository(self.session).without(project, words)

    async def forget(self, project: UUID) -> None:
        await DocumentRepository(self.session).forget(project)

    async def indexing(self, project: UUID, visible: VisibleProjects) -> bool:
        known = (await ProjectRepository(self.session).many([project])).get(project)
        if known is None or not visible.sees(known):
            return False
        index = await IndexRepository(self.session).get(project)
        return index is None or index.indexed_commit is None
