from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from atlas_gitdoc import CommitMessage

from ..repo import Commit, RepoHost

__all__ = ["Standing", "commits_after"]

MAX_PAGES = 10


@dataclass(frozen=True)
class Standing:
    commit_id: str
    undone_by: str | None = None
    restored_by: str | None = None

    def after(self, later: Iterable[Commit]) -> Standing:
        now = self
        for commit in later:
            target = CommitMessage.parse(commit.message).reverts
            if target is None:
                continue
            if target == now.undone_by:
                now = Standing(self.commit_id, None, commit.commit_id)
            elif target in (self.commit_id, now.restored_by):
                now = Standing(self.commit_id, commit.commit_id, None)
        return now


async def commits_after(
    host: RepoHost, project: UUID, head: str, seen: str | None
) -> tuple[list[Commit], bool]:
    newest_first: list[Commit] = []
    # 逐个：提交记录只能一页一页往回翻，翻到看过的那一次为止
    for page in range(1, MAX_PAGES + 1):
        log = await host.log(project, head, page=page)
        for commit in log.items:
            if commit.commit_id == seen:
                return newest_first[::-1], True
            newest_first.append(commit)
        if not log.more:
            break
    return newest_first[::-1], False
