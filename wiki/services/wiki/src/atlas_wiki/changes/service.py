from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID

from atlas_base import localize
from atlas_gitdoc import CommitMessage, LinkRewriter

from ..access import Caller
from ..content import ContentService, Tree, extension_of, kind_of
from ..errors import Invalid
from ..i18n import t
from ..params import Limiter, Limits
from ..projects import Project
from ..repo import Change, ChangeKind, FileWrite, RepoHost
from ..search import SearchService
from .compare import Compared, compare
from .model import (
    CommitDiff,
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
from .saving import Draft, Saver
from .standing import Standing, commits_after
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
        content: ContentService,
        host: RepoHost,
        search: SearchService,
        limits: Limiter,
        saver: Saver,
    ) -> None:
        self._content = content
        self._host = host
        self._search = search
        self._limits = limits
        self._saver = saver
        self._uploads = Uploads(content, host, limits)
        self._undo = Undo(content, host)

    async def stage(self, caller: Caller, name: str, chunks: AsyncIterator[bytes]) -> Staged:
        return await self._uploads.stage(caller, name, chunks)

    async def unstage(self, caller: Caller, staged: Sequence[str]) -> None:
        await self._uploads.drop(caller, staged)

    async def upload(
        self, caller: Caller, project: Project, folder: str, files: Sequence[StagedUse]
    ) -> Done:
        if not files or len(files) > MAX_UPLOADS:
            raise Invalid("UPLOAD_COUNT", t("file.uploadCount", max_uploads=MAX_UPLOADS))
        at = FilePolicy.folder(folder)
        limits = await self._limits.load()
        wanted: dict[str, StagedUse] = {}
        for f in files:
            name = FilePolicy.name(f.name)
            FilePolicy.size(name, self._uploads.size_of(f.id), limits)
            path = f"{at}/{name}" if at else name
            if path in wanted:
                raise Invalid("UPLOAD_TWICE", t("file.selectedTwice", name=name))
            wanted[path] = f

        def check(tree: Tree) -> None:
            for path, f in wanted.items():
                if f.expected is not None:
                    FilePolicy.current(tree, path, f.expected)
                else:
                    FilePolicy.free(tree, path)
            FilePolicy.count(tree, sum(f.expected is None for f in wanted.values()), limits)

        names = [PurePosixPath(p).name for p in wanted]
        title = (
            t("commit.upload", name=names[0])
            if len(names) == 1
            else t("commit.uploadMany", count=len(names))
        )
        return await self._save_uploads(caller, project, title, wanted, check)

    async def replace(self, caller: Caller, project: Project, path: str, file: StagedUse) -> Done:
        FilePolicy.same_type(path, file.name)
        FilePolicy.size(file.name, self._uploads.size_of(file.id), await self._limits.load())

        def check(tree: Tree) -> None:
            FilePolicy.current(tree, path, file.expected or "")

        title = t("commit.uploadVersion", name=PurePosixPath(path).name)
        return await self._save_uploads(caller, project, title, {path: file}, check)

    async def _save_uploads(
        self,
        caller: Caller,
        project: Project,
        title: str,
        files: dict[str, StagedUse],
        check: Callable[[Tree], None],
    ) -> Done:
        uuid = project.project_uuid
        staged = [(path, f.id) for path, f in files.items()]
        now = await self._saver.latest(project)
        check(now)
        stored = await self._uploads.store_large(caller, uuid, now, staged)

        async def plan(tree: Tree) -> Draft:
            check(tree)
            writes = await self._uploads.writes(caller, uuid, tree, staged, stored)
            only = next(iter(files)) if len(files) == 1 else None
            return Draft(CommitMessage(localize(title)), writes, only)

        done = await self._saver.save(caller, project, plan)
        await self._uploads.drop(caller, [f.id for f in files.values()])
        return done

    async def rename(
        self, caller: Caller, project: Project, path: str, expected: str, name: str
    ) -> Done:
        before = PurePosixPath(path)
        clean = FilePolicy.name(name)
        if before.suffix and extension_of(clean) != extension_of(path):
            clean = f"{clean}{before.suffix}"
        to = str(before.with_name(clean))
        if to == path:
            raise Invalid("FILE_NAME_INVALID", t("file.nameRequired"))

        async def plan(tree: Tree) -> Draft:
            entry = FilePolicy.current(tree, path, expected)
            FilePolicy.not_home(tree, entry, t("file.homeRename"))
            FilePolicy.free(tree, to)
            linked = await self._mentioning(project.project_uuid, tree, before.name)
            changed = await asyncio.to_thread(LinkRewriter.moved, linked, path, to)
            own = changed.pop(path, None)
            writes = [
                FileWrite(to, own.encode() if own is not None else None, expected, path),
                *self._linked(tree, changed),
            ]
            title = t("commit.rename", before=before.name, after=clean)
            return Draft(CommitMessage(localize(title)), writes, to, sorted(changed))

        return await self._saver.save(caller, project, plan)

    async def delete(self, caller: Caller, project: Project, path: str, expected: str) -> Done:
        name = PurePosixPath(path).name

        async def plan(tree: Tree) -> Draft:
            entry = FilePolicy.current(tree, path, expected)
            FilePolicy.not_home(tree, entry, t("file.homeDelete"))
            linked = await self._mentioning(project.project_uuid, tree, name)
            changed = await asyncio.to_thread(LinkRewriter.removed, linked, path)
            writes = [FileWrite(path, None, expected), *self._linked(tree, changed)]
            title = t("commit.delete", name=name)
            return Draft(CommitMessage(localize(title)), writes, None, sorted(changed))

        return await self._saver.save(caller, project, plan)

    async def revert(self, caller: Caller, project: Project, commit_id: str) -> Done:
        async def plan(tree: Tree) -> Draft:
            undone = await self._undo.plan(project.project_uuid, commit_id, tree)
            return Draft(undone.message, undone.writes)

        return await self._saver.save(caller, project, plan)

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

    async def history(
        self, project: UUID, head: str | None, path: str | None, cursor: str | None
    ) -> HistoryPage:
        if cursor is None and head is None:
            return HistoryPage([], None)
        at = Cursor(head or "", path) if cursor is None else Cursor.load(cursor)
        if at is None:
            raise Invalid("CURSOR_INVALID", t("history.badCursor"))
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

    async def standing(self, project: UUID, head: str, commit_id: str) -> Standing:
        later, found = await commits_after(self._host, project, head, commit_id)
        return Standing(commit_id).after(later) if found else Standing(commit_id)

    async def diff(self, project: UUID, commit_id: str) -> CommitDiff:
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
        return CommitDiff(HistoryEntry.of(commit), old.commit_id or None, files, len(shown))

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
            rows=found.rows,
            truncated=found.truncated,
            format_only=found.format_only,
        )
