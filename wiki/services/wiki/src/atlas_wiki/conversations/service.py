from __future__ import annotations

import logging
from collections.abc import Collection
from uuid import UUID

from atlas_base import utcnow
from atlas_gitdoc import CommitMessage
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller
from ..changes import ChangeService, Standing, commits_after
from ..errors import WikiError
from ..projects import ProjectRepository
from ..repo import Commit, RepoHost
from .model import ConversationChanges, ConversationProject, changed_file
from .repository import ConversationRepository

__all__ = ["ConversationService", "thread_of"]

logger = logging.getLogger(__name__)

MAX_CHANGES = 200


def thread_of(text: str | None) -> UUID | None:
    try:
        return UUID(text) if text else None
    except ValueError:
        return None


class ConversationService:
    def __init__(
        self,
        session: AsyncSession,
        access: AccessControl,
        host: RepoHost,
        changes: ChangeService,
    ) -> None:
        self.repo = ConversationRepository(session)
        self._projects = ProjectRepository(session)
        self._access = access
        self._host = host
        self._changes = changes

    async def prepare(self, thread: UUID, project: UUID, head: str | None) -> None:
        await self.repo.prepare(thread, project, head, utcnow())

    async def changes(self, caller: Caller, thread: UUID) -> ConversationChanges:
        prepared = await self.repo.projects(thread)
        visible = await self._access.visible(caller)
        known = await self._projects.many([p.project_uuid for p in prepared])
        await self._catch_up([p for p in prepared if p.project_uuid in known])
        shown = {i: p for i, p in known.items() if visible.sees(p)}
        found = [c for c in await self.repo.latest(thread, MAX_CHANGES) if c.project_uuid in known]
        return ConversationChanges(
            [shown[p.project_uuid] for p in prepared if p.project_uuid in shown],
            [c for c in found if c.project_uuid in shown],
            [c.at for c in found if c.project_uuid not in shown],
            visible,
        )

    async def _catch_up(self, prepared: Collection[ConversationProject]) -> None:
        if not prepared:
            return
        try:
            heads = await self._host.heads([p.project_uuid for p in prepared])
        except WikiError as exc:
            logger.info("Git 服务连不上，对话的改动先用已经记下的：%s", exc.code)
            return
        # 逐个：代码仓库一次只能翻一个项目的提交记录，只翻有新提交的
        for place in prepared:
            head = heads[place.project_uuid].commit
            if head is None or head == place.seen_commit:
                continue
            try:
                await self._follow(place, head)
            except WikiError as exc:
                logger.info("项目 %s 的新提交下次再看：%s", place.project_uuid, exc.code)

    async def _follow(self, place: ConversationProject, head: str) -> None:
        thread, project = place.thread_uuid, place.project_uuid
        later, _ = await commits_after(self._host, project, head, place.seen_commit)
        known = await self.repo.known(thread, project)
        for change in known:
            change.stand(change.standing.after(later))
        have = {c.commit_id for c in known}
        rows = []
        # 逐个：两次提交的差别一次只能比一对，只比这段对话自己的提交
        for i, commit in enumerate(later):
            if commit.commit_id not in have and self._made_by(thread, commit):
                diff = await self._changes.diff(project, commit.commit_id)
                stands = Standing(commit.commit_id).after(later[i + 1 :])
                rows.append(
                    {
                        "thread_uuid": thread,
                        "project_uuid": project,
                        "commit_id": commit.commit_id,
                        "at": diff.entry.at,
                        "title": diff.entry.title,
                        "author": diff.entry.author,
                        "edited_by": diff.entry.edited_by,
                        "source": diff.entry.source,
                        "reverts": diff.entry.reverts,
                        "undone_by": stands.undone_by,
                        "restored_by": stands.restored_by,
                        "files": [changed_file(f) for f in diff.files],
                        "total": diff.total,
                    }
                )
        await self.repo.add(rows)
        await self.repo.seen(thread, project, head)

    @staticmethod
    def _made_by(thread: UUID, commit: Commit) -> bool:
        return thread_of(CommitMessage.parse(commit.message).conversation) == thread

    async def forget(self, project: UUID) -> None:
        await self.repo.forget([project])
