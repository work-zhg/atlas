from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_gitdoc import CommitMessage
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller
from ..content import Tree
from ..errors import Conflict
from ..i18n import t
from ..locks import Locks
from ..projects import Project, ProjectService
from ..repo import CommitRequest, FileWrite, RepoFault, RepoHost, repo_error
from ..search import SearchService
from .authors import Authors
from .model import Done

__all__ = ["Draft", "Plan", "Saver"]

logger = logging.getLogger(__name__)

WAIT_S = 30.0
TRIES = 3


@dataclass(frozen=True)
class Draft:
    message: CommitMessage
    writes: Sequence[FileWrite]
    path: str | None = None
    updated_links: Sequence[str] = ()


type Plan = Callable[[Tree], Awaitable[Draft]]


class Saver:
    def __init__(
        self,
        session: AsyncSession,
        projects: ProjectService,
        host: RepoHost,
        search: SearchService,
        authors: Authors,
        locks: Locks,
    ) -> None:
        self._session = session
        self._projects = projects
        self._host = host
        self._search = search
        self._authors = authors
        self._locks = locks

    async def latest(self, project: Project) -> Tree:
        head, tree = await self._projects.tree(project)
        if head.stale:
            raise repo_error(RepoFault.UNREACHABLE)
        return tree

    async def save(self, caller: Caller, project: Project, plan: Plan) -> Done:
        await self._session.commit()
        async with self._locks.hold("save", project.project_uuid, wait_s=WAIT_S) as held:
            if held:
                request_id = uuid7()
                # 逐个：被 Git 推送抢先了，才按最新的内容重做一次
                for _ in range(TRIES):
                    draft = await plan(await self.latest(project))
                    done = await self._commit(caller, project, request_id, draft)
                    if done is not None:
                        return done
        raise Conflict("PROJECT_BUSY", t("file.busySaving"))

    async def _commit(
        self, caller: Caller, project: Project, request_id: UUID, draft: Draft
    ) -> Done | None:
        await self._session.commit()
        author = self._authors.own(caller)
        request = CommitRequest(request_id, author, draft.message.render(), draft.writes)
        try:
            commit = await self._host.commit(project.project_uuid, request)
        except Conflict as exc:
            if exc.code != "FILE_STALE":
                raise
            logger.info("项目 %s 保存时有新的提交，按最新的内容重做", project.project_uuid)
            return None
        project.last_commit, project.last_commit_at = commit, utcnow()
        await self._search.want(project.project_uuid, commit)
        await self._session.commit()
        self._search.update_soon(project.project_uuid)
        return Done(commit, draft.path, draft.updated_links)
