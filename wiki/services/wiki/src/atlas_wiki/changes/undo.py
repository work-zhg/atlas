from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import current_locale
from atlas_gitdoc import CommitMessage, FileChange, FileEdit, RevertPlanner, touched_by

from ..content import ContentService, Tree, kind_of
from ..errors import Conflict, NotFound
from ..i18n import t
from ..repo import Change, ChangeKind, Commit, FileWrite, RepoHost, TreeEntry
from .large import pointer_of
from .model import HistoryEntry

__all__ = ["Undo", "Undone"]

MERGE_BYTES = 5 * 1024 * 1024
MAX_LATER = 30
_MARK = b"\x00blob:"


@dataclass(frozen=True)
class Undone:
    message: CommitMessage
    writes: Sequence[FileWrite]


class Undo:
    def __init__(self, content: ContentService, host: RepoHost) -> None:
        self._content = content
        self._host = host

    async def commit(self, project: UUID, commit_id: str) -> Commit:
        try:
            found = (await self._host.log(project, commit_id)).items
        except NotFound:
            found = []
        if not found:
            raise NotFound("COMMIT_NOT_FOUND", t("history.missing"))
        return found[0]

    async def plan(self, project: UUID, commit_id: str, head: Tree) -> Undone:
        commit = await self.commit(project, commit_id)
        if not commit.parents:
            raise Conflict("FIRST_COMMIT", t("undo.firstCommit"))
        parent = commit.parents[0]
        changes = await self._host.changes(project, parent, commit.commit_id)
        since = await self._host.changes(project, commit.commit_id, head.commit_id)
        moved = {c.old_path: c.path for c in since if c.kind == ChangeKind.RENAMED and c.old_path}
        old = await self._content.tree(project, parent)
        new = await self._content.tree(project, commit.commit_id)
        # 逐个：代码仓库一次只能读一个文件，读过的在内容缓存里
        files = [await self._change(project, c, old, new) for c in changes]
        named = {p for c in changes for p in (c.path, c.old_path) if p is not None}
        now = await self._now(project, head, {moved.get(p, p) for p in named} | named)
        plan = await asyncio.to_thread(RevertPlanner.plan, files, now, moved)
        if plan.blocked:
            later = await self._later(project, commit, plan.blocked, files, head)
            raise Conflict(
                "REVERT_BLOCKED",
                t("undo.laterChanges"),
                paths=list(plan.blocked),
                blocked_by=[
                    {"commit_id": e.commit_id, "title": e.title, "author": e.author}
                    for e in map(HistoryEntry.of, later)
                ],
            )
        if not plan.edits:
            raise Conflict("NOTHING_TO_REVERT", t("undo.alreadyDone"))
        # 逐个：同上，只有恢复 Office、图片这些整份换的文件才要读
        writes = [await self._write(project, e, old, head) for e in plan.edits]
        message = CommitMessage.parse(commit.message).undoing(
            commit.commit_id, locale=current_locale()
        )
        return Undone(message, writes)

    async def _change(self, project: UUID, c: Change, old: Tree, new: Tree) -> FileChange:
        before = old.find(c.old_path) if c.old_path is not None else None
        after = new.find(c.path) if c.kind != ChangeKind.DELETED else None
        return FileChange(
            after.path if after is not None else None,
            before.path if before is not None else None,
            await self._bytes(project, old.commit_id, before),
            await self._bytes(project, new.commit_id, after),
        )

    async def _bytes(self, project: UUID, commit: str, entry: TreeEntry | None) -> bytes | None:
        if entry is None:
            return None
        if kind_of(entry.path).plain and entry.size <= MERGE_BYTES:
            return await self._content.read(project, commit, entry)
        return _MARK + entry.blob_id.encode()

    async def _now(self, project: UUID, head: Tree, paths: Collection[str]) -> dict[str, bytes]:
        out = {}
        # 逐个：代码仓库一次只能读一个文件，读过的在内容缓存里
        for path in sorted(paths):
            data = await self._bytes(project, head.commit_id, head.find(path))
            if data is not None:
                out[path] = data
        return out

    async def _write(self, project: UUID, edit: FileEdit, old: Tree, head: Tree) -> FileWrite:
        now = head.find(edit.from_path or edit.path)
        content = edit.content
        if content is not None and content.startswith(_MARK):
            blob = content[len(_MARK) :].decode()
            entry = next(e for e in old.entries if e.blob_id == blob)
            content = pointer_of(entry) or await self._content.read(project, old.commit_id, entry)
        return FileWrite(edit.path, content, now.blob_id if now else None, edit.from_path)

    async def _later(
        self,
        project: UUID,
        commit: Commit,
        paths: Sequence[str],
        files: Sequence[FileChange],
        head: Tree,
    ) -> list[Commit]:
        by_path: Mapping[str, FileChange] = {f.path or f.old_path or "": f for f in files}
        found: dict[str, Commit] = {}
        # 逐个：历史只能按文件一个一个问，挡住撤销的文件一般只有一两个
        for path in paths:
            after = await self._since(project, commit, path, head)
            change = by_path.get(path)
            for c in await self._touching(project, path, change, after):
                found[c.commit_id] = c
        return sorted(found.values(), key=lambda c: c.at, reverse=True)

    async def _since(self, project: UUID, commit: Commit, path: str, head: Tree) -> list[Commit]:
        out: list[Commit] = []
        page = 1
        # 逐个：一页一页往回翻，翻到要撤销的那一次为止
        while len(out) < MAX_LATER:
            log = await self._host.log(project, head.commit_id, path=path, page=page)
            for c in log.items:
                if c.commit_id == commit.commit_id or c.at < commit.at:
                    return out
                out.append(c)
            if not log.more:
                return out
            page += 1
        return out[:MAX_LATER]

    async def _touching(
        self, project: UUID, path: str, change: FileChange | None, after: list[Commit]
    ) -> list[Commit]:
        if change is None or change.before is None or change.after is None:
            return after
        if len(after) >= MAX_LATER or change.after.startswith(_MARK):
            return after
        oldest_first = list(reversed(after))
        versions = []
        # 逐个：后来的每一版都要看一眼改的是不是同样的行，最多 30 版
        for c in oldest_first:
            tree = await self._content.tree(project, c.commit_id)
            data = await self._bytes(project, c.commit_id, tree.find(path))
            if data is None:
                return after
            versions.append(data)
        hit = await asyncio.to_thread(touched_by, change.before, change.after, versions)
        return [oldest_first[i] for i in hit] or after
