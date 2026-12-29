from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_gitdoc import CommitMessage, LinkRewriter
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller
from ..content import ContentService, Tree, extension_of, kind_of
from ..errors import Conflict, Invalid
from ..params import Limiter, Limits
from ..projects import Project
from ..repo import Change, ChangeKind, CommitRequest, FileWrite, RepoHost
from ..search import SearchService
from .authors import Authors
from .compare import Compared, compare
from .model import (
    Cursor,
    Done,
    FileDiff,
    HistoryEntry,
    HistoryPage,
    Staged,
    StagedUse,
    Way,
)
from .policy import FilePolicy
from .undo import Undo
from .uploads import Uploads

__all__ = ["ChangeService"]

MAX_UPLOADS = 50
MAX_FILES = 50
TEXT_BYTES = 5 * 1024 * 1024
OFFICE_BYTES = 20 * 1024 * 1024


class ChangeService:
    def __init__(
        self,
        session: AsyncSession,
        content: ContentService,
        host: RepoHost,
        search: SearchService,
        limits: Limiter,
        authors: Authors,
    ) -> None:
        self.session = session
        self._content = content
        self._host = host
        self._search = search
        self._limits = limits
        self._authors = authors
        self._uploads = Uploads(content, host, limits)
        self._undo = Undo(content, host)

    async def stage(self, caller: Caller, name: str, chunks: AsyncIterator[bytes]) -> Staged:
        return await self._uploads.stage(caller, name, chunks)

    async def unstage(self, caller: Caller, staged: Sequence[str]) -> None:
        await self._uploads.drop(caller, staged)

    async def upload(
        self, caller: Caller, project: Project, tree: Tree, folder: str, files: Sequence[StagedUse]
    ) -> Done:
        if not files or len(files) > MAX_UPLOADS:
            raise Invalid("UPLOAD_COUNT", f"一次上传 1 到 {MAX_UPLOADS} 个文件")
        at = FilePolicy.folder(folder)
        limits = await self._limits.load()
        wanted: dict[str, StagedUse] = {}
        for f in files:
            name = FilePolicy.name(f.name)
            FilePolicy.size(name, self._uploads.size_of(f.id), limits)
            path = f"{at}/{name}" if at else name
            now = tree.find(path)
            if path in wanted:
                raise Invalid("UPLOAD_TWICE", f"「{name}」选了两次")
            if (now.blob_id if now is not None else None) != f.expected:
                raise Conflict("FILE_STALE", f"「{name}」已更新，请重试", path=path)
            wanted[path] = f
        FilePolicy.count(tree, sum(tree.find(p) is None for p in wanted), limits)
        names = [PurePosixPath(p).name for p in wanted]
        title = f"上传：{names[0]}" if len(names) == 1 else f"上传 {len(names)} 个文件"
        return await self._save_uploads(caller, project, tree, title, wanted)

    async def replace(
        self, caller: Caller, project: Project, tree: Tree, path: str, file: StagedUse
    ) -> Done:
        FilePolicy.current(tree, path, file.expected or "")
        FilePolicy.same_type(path, file.name)
        FilePolicy.size(file.name, self._uploads.size_of(file.id), await self._limits.load())
        title = f"上传新版本：{PurePosixPath(path).name}"
        return await self._save_uploads(caller, project, tree, title, {path: file})

    async def _save_uploads(
        self,
        caller: Caller,
        project: Project,
        tree: Tree,
        title: str,
        files: dict[str, StagedUse],
    ) -> Done:
        staged = [(path, f.id) for path, f in files.items()]
        writes = await self._uploads.writes(caller, project.project_uuid, tree, staged)
        commit = await self._commit(caller, project, CommitMessage(title), writes)
        await self._uploads.drop(caller, [f.id for f in files.values()])
        return Done(commit, next(iter(files)) if len(files) == 1 else None)

    async def rename(
        self, caller: Caller, project: Project, tree: Tree, path: str, expected: str, name: str
    ) -> Done:
        entry = FilePolicy.current(tree, path, expected)
        FilePolicy.not_home(tree, entry, "重命名")
        before = PurePosixPath(path)
        clean = FilePolicy.name(name)
        if before.suffix and extension_of(clean) != extension_of(path):
            clean = f"{clean}{before.suffix}"
        to = str(before.with_name(clean))
        if to == path:
            raise Invalid("FILE_NAME_INVALID", "请输入新的名称")
        if tree.find(to) is not None:
            raise Conflict("FILE_EXISTS", f"已有同名文件「{clean}」")
        linked = await self._mentioning(project.project_uuid, tree, before.name)
        changed = await asyncio.to_thread(LinkRewriter.moved, linked, path, to)
        own = changed.pop(path, None)
        writes = [
            FileWrite(to, own.encode() if own is not None else None, expected, path),
            *self._linked(tree, changed),
        ]
        title = f"重命名：{before.name} 改为 {clean}"
        commit = await self._commit(caller, project, CommitMessage(title), writes)
        return Done(commit, to, sorted(changed))

    async def delete(
        self, caller: Caller, project: Project, tree: Tree, path: str, expected: str
    ) -> Done:
        entry = FilePolicy.current(tree, path, expected)
        FilePolicy.not_home(tree, entry, "删除")
        name = PurePosixPath(path).name
        linked = await self._mentioning(project.project_uuid, tree, name)
        changed = await asyncio.to_thread(LinkRewriter.removed, linked, path)
        writes = [FileWrite(path, None, expected), *self._linked(tree, changed)]
        commit = await self._commit(caller, project, CommitMessage(f"删除：{name}"), writes)
        return Done(commit, None, sorted(changed))

    async def revert(self, caller: Caller, project: Project, tree: Tree, commit_id: str) -> Done:
        undone = await self._undo.plan(project.project_uuid, commit_id, tree)
        return Done(await self._commit(caller, project, undone.message, undone.writes))

    @staticmethod
    def _linked(tree: Tree, changed: dict[str, str]) -> list[FileWrite]:
        blobs = {e.path: e.blob_id for e in tree.entries}
        return [FileWrite(p, text.encode(), blobs[p]) for p, text in sorted(changed.items())]

    async def _mentioning(self, project: UUID, tree: Tree, name: str) -> dict[str, str]:
        special = quote(name, safe="".join(c for c in name if ord(c) > 127))
        clean = await self._search.without(project, {name, quote(name), special})
        out: dict[str, str] = {}
        # 逐个：只读索引里提到这个名称的，和索引还没跟上的；代码仓库一次只能读一个文件
        for entry in tree.markdown():
            if clean.get(entry.path) == entry.blob_id or entry.size > TEXT_BYTES:
                continue
            data = await self._content.read(project, tree.commit_id, entry)
            try:
                out[entry.path] = data.decode()
            except UnicodeDecodeError:
                continue
        return out

    async def _commit(
        self,
        caller: Caller,
        project: Project,
        message: CommitMessage,
        writes: Sequence[FileWrite],
    ) -> str:
        commit = await self._host.commit(
            project.project_uuid,
            CommitRequest(uuid7(), self._authors.own(caller), message.render(), writes),
        )
        project.last_commit, project.last_commit_at = commit, utcnow()
        await self._search.want(project.project_uuid, commit)
        await self.session.commit()
        self._search.update_soon(project.project_uuid)
        return commit

    async def history(
        self, project: UUID, head: str | None, path: str | None, cursor: str | None
    ) -> HistoryPage:
        if cursor is None and head is None:
            return HistoryPage([], None)
        at = Cursor(head or "", path) if cursor is None else Cursor.load(cursor)
        if at is None:
            raise Invalid("CURSOR_INVALID", "翻页的位置不对，请重新打开修改记录")
        log = await self._host.log(project, at.start, path=at.path, page=at.page)
        items = [HistoryEntry.of(c, at.path) for c in log.items]
        if log.more:
            return HistoryPage(items, Cursor(at.start, at.path, at.page + 1).dump())
        if at.path is None or not log.items or not log.items[-1].parents:
            return HistoryPage(items, None)
        first = log.items[-1]
        parent = first.parents[0]
        born = await self._host.changes(project, parent, first.commit_id)
        before = next(
            (c.old_path for c in born if c.kind == ChangeKind.RENAMED and c.path == at.path), None
        )
        return HistoryPage(items, Cursor(parent, before).dump() if before else None)

    async def diff(self, project: UUID, commit_id: str) -> tuple[HistoryEntry, list[FileDiff], int]:
        commit = await self._undo.commit(project, commit_id)
        new = await self._content.tree(project, commit.commit_id)
        if commit.parents:
            old = await self._content.tree(project, commit.parents[0])
            changes = await self._host.changes(project, old.commit_id, new.commit_id)
        else:
            old = Tree("", [])
            changes = [Change(ChangeKind.ADDED, e.path, e.blob_id) for e in new.entries]
        shown = [c for c in changes if not c.path.startswith(".") and "/." not in c.path]
        limits = await self._limits.load()
        # 逐个：代码仓库一次只能读一个文件，读过的在内容缓存里；最多比 MAX_FILES 个
        files = [await self._file(project, c, old, new, limits) for c in shown[:MAX_FILES]]
        return HistoryEntry.of(commit), files, len(shown)

    async def _file(
        self, project: UUID, change: Change, old: Tree, new: Tree, limits: Limits
    ) -> FileDiff:
        before = old.find(change.old_path) if change.old_path is not None else None
        after = new.find(change.path) if change.kind != ChangeKind.DELETED else None
        kind = kind_of(change.path)
        most = TEXT_BYTES if kind.plain else OFFICE_BYTES
        found = Compared(Way.SIZE)
        renamed = before is not None and after is not None and before.blob_id == after.blob_id
        if kind.agent_editable and not renamed:
            sides = [
                await self._content.read(project, tree.commit_id, e) if e is not None else None
                for tree, e in ((old, before), (new, after))
                if e is None or e.size <= most
            ]
            if len(sides) == 2:
                found = await asyncio.to_thread(compare, kind, sides[0], sides[1], limits)
        return FileDiff(
            path=change.path,
            old_path=change.old_path if change.kind == ChangeKind.RENAMED else None,
            kind=kind,
            change=change.kind,
            way=found.way,
            old_size=before.size if before is not None else None,
            new_size=after.size if after is not None else None,
            added=found.added,
            removed=found.removed,
            hunks=found.hunks,
            cells=found.cells,
            truncated=found.truncated,
            format_only=found.format_only,
        )
