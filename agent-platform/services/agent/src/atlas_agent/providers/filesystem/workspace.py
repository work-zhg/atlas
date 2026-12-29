from __future__ import annotations

import base64
import fnmatch
import logging
import posixpath
from collections.abc import Callable, Iterable
from typing import Any, TypeVar
from uuid import UUID

from atlas_engine.contracts import (
    EDIT_MAX_BYTES,
    SEARCH_MAX_KEYS,
    DeleteResult,
    EditResult,
    ReadResult,
    SearchResult,
    WriteResult,
    create_file_data,
    slice_read_response,
)

from ...domain.workspace_layout import WorkspaceLayout
from ...i18n import t
from .objects import STORAGE_ERRORS
from .paths import FilePath, PathEscape, PathGate
from .router import StoreRouter, WorkspaceRouting
from .stores import FileStore, ObjectStoreFiles

__all__ = ["READ_MAX_BYTES", "FileTooLarge", "Workspace", "is_hidden"]

logger = logging.getLogger(__name__)
T = TypeVar("T")

READ_MAX_BYTES = 8 * 1024 * 1024


class FileTooLarge(ValueError):
    def __init__(self, path: str, size: int, limit: int) -> None:
        super().__init__(t("file.tooManyBytes", path=path, size=size, limit=limit))
        self.size = size
        self.limit = limit


class Workspace:
    def __init__(
        self,
        client: Any,
        *,
        bucket: str,
        user_id: UUID | str,
        thread_id: UUID | str,
        workspace_dir: str,
        skills: Iterable[tuple[str, int | str]] = (),
        routing: WorkspaceRouting | None = None,
        space: str | None = None,
    ) -> None:
        self.layout = WorkspaceLayout.of(user_id, thread_id, workspace_dir, space=space)
        self.gate = PathGate(self.layout, skills)
        self.objects = ObjectStoreFiles(client, bucket, self.layout)
        self._router = StoreRouter(self.objects, routing)
        self._s3 = client
        self._bucket = bucket

    @property
    def workdir(self) -> str:
        return self.layout.workdir

    def key_of(self, path: str) -> str:
        return self.objects.key(self.gate.resolve(path))

    async def _routed(
        self,
        fn: Callable[[FileStore], T],
        *,
        refuse: Callable[[str], T] | None,
        failed: Callable[[str], T] | None = None,
    ) -> T:
        try:
            return await self._router.run(fn, refuse=refuse)
        except STORAGE_ERRORS as exc:
            report, action = (refuse, "写") if refuse is not None else (failed, "读")
            if report is None:
                raise
            logger.warning("对象存储出错，这次%s没做成：%r", action, exc)
            return report(f"文件暂时不可{action}：文件存储出错了，请稍后重试")

    def read(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return ReadResult(error=str(exc))
        return self._read(fp, path, offset, limit, self.objects)

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return ReadResult(error=str(exc))
        return await self._routed(
            lambda store: self._read(fp, path, offset, limit, store),
            refuse=None,
            failed=lambda msg: ReadResult(error=msg),
        )

    async def aread_bytes(self, path: str, *, max_bytes: int) -> bytes:
        fp = self.gate.resolve(path)

        def get(store: FileStore) -> bytes:
            size = store.size(fp)
            if size is None:
                raise FileNotFoundError(path)
            if size > max_bytes:
                raise FileTooLarge(path, size, max_bytes)
            return store.get(fp)

        return await self._routed(get, refuse=None)

    @staticmethod
    def _read(fp: FilePath, path: str, offset: int, limit: int, store: FileStore) -> ReadResult:
        size = store.size(fp)
        if size is None:
            return ReadResult(error=f"File '{path}' not found")
        if size > READ_MAX_BYTES:
            return ReadResult(
                error=(
                    f"File '{path}' is {size} bytes, over the {READ_MAX_BYTES}-byte "
                    f"read limit. Use execute to page through it "
                    f"(e.g. `sed -n '1,200p' {path}`)."
                )
            )
        body = store.get(fp)
        try:
            content = body.decode("utf-8")
        except UnicodeDecodeError:
            return ReadResult(
                file_data=create_file_data(
                    base64.b64encode(body).decode("ascii"), encoding="base64"
                )
            )
        return slice_read_response(create_file_data(content), offset, limit)

    def search(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult:
        try:
            fp = self.gate.resolve_prefix(prefix)
        except PathEscape as exc:
            return SearchResult(error=str(exc))
        return self._search(fp, prefix, pattern, max_keys, self.objects)

    async def asearch(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult:
        try:
            fp = self.gate.resolve_prefix(prefix)
        except PathEscape as exc:
            return SearchResult(error=str(exc))
        return await self._routed(
            lambda store: self._search(fp, prefix, pattern, max_keys, store),
            refuse=None,
            failed=lambda msg: SearchResult(error=msg),
        )

    def _search(
        self, fp: FilePath, prefix: str, pattern: str | None, max_keys: int, store: FileStore
    ) -> SearchResult:
        recursive = bool(pattern and "**" in pattern)
        include_hidden = is_hidden(prefix.lstrip("/"))
        keys: list[str] = []
        prefixes: list[str] = []
        truncated = False
        for page_files, page_dirs in store.pages(fp, recursive=recursive):
            for rel in page_files:
                if rel.endswith("/"):
                    continue
                shown = self.gate.shown(rel)
                if not include_hidden and is_hidden(shown):
                    continue
                if pattern and not (
                    _matches(shown, pattern) or _matches(self.gate.local(rel), pattern)
                ):
                    continue
                if len(keys) >= max_keys:
                    truncated = True
                    break
                keys.append(shown)
            for rel in page_dirs:
                shown = self.gate.shown(rel)
                if include_hidden or not is_hidden(shown):
                    prefixes.append(shown)
            if truncated:
                break
        return SearchResult(keys=keys, common_prefixes=prefixes, truncated=truncated)

    def write(self, path: str, content: str) -> WriteResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return WriteResult(error=str(exc))
        return self._write(fp, path, content.encode("utf-8"), self.objects)

    async def awrite(self, path: str, content: str) -> WriteResult:
        return await self.aput(path, content.encode("utf-8"))

    async def aput(self, path: str, data: bytes) -> WriteResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return WriteResult(error=str(exc))
        return await self._routed(
            lambda store: self._write(fp, path, data, store),
            refuse=lambda msg: WriteResult(error=msg),
        )

    @staticmethod
    def _write(fp: FilePath, path: str, data: bytes, store: FileStore) -> WriteResult:
        store.put(fp, data)
        return WriteResult(path=path)

    def edit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return EditResult(error=str(exc))
        return self._edit(fp, path, old_string, new_string, replace_all, self.objects)

    async def aedit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return EditResult(error=str(exc))
        return await self._routed(
            lambda store: self._edit(fp, path, old_string, new_string, replace_all, store),
            refuse=lambda msg: EditResult(error=msg),
        )

    @staticmethod
    def _edit(
        fp: FilePath,
        path: str,
        old_string: str,
        new_string: str,
        replace_all: bool,
        store: FileStore,
    ) -> EditResult:
        size = store.size(fp)
        if size is None:
            return EditResult(error=f"File '{path}' not found")
        if size > EDIT_MAX_BYTES:
            return EditResult(
                error=(
                    f"File '{path}' is {size} bytes, over the {EDIT_MAX_BYTES}-byte "
                    f"edit limit (object storage cannot edit in place — the whole "
                    f"object must be rewritten). Use execute with sed instead."
                )
            )
        try:
            content = store.get(fp).decode("utf-8")
        except UnicodeDecodeError:
            return EditResult(error=f"File '{path}' is not utf-8 text; cannot edit")

        count = content.count(old_string)
        if count == 0:
            return EditResult(error=f"String not found in '{path}': {old_string!r}")
        if count > 1 and not replace_all:
            return EditResult(
                error=(
                    f"String appears {count} times in '{path}'. "
                    f"Pass replace_all=true, or give a longer unique string."
                )
            )
        updated = (
            content.replace(old_string, new_string)
            if replace_all
            else content.replace(old_string, new_string, 1)
        )
        body = updated.encode("utf-8")
        store.put(fp, body)
        return EditResult(path=path, occurrences=count if replace_all else 1, size_bytes=len(body))

    def delete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        try:
            fp = self._delete_target(path, recursive)
        except PathEscape as exc:
            return DeleteResult(error=str(exc))
        return self._delete(fp, path, recursive, self.objects)

    async def adelete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        try:
            fp = self._delete_target(path, recursive)
        except PathEscape as exc:
            return DeleteResult(error=str(exc))
        return await self._routed(
            lambda store: self._delete(fp, path, recursive, store),
            refuse=lambda msg: DeleteResult(error=msg),
        )

    async def adelete_many(self, files: list[str], dirs: list[str]) -> DeleteResult:
        try:
            targets = [self._delete_target(p, False) for p in files]
            prefixes = [self._delete_target(p, True) for p in dirs]
        except PathEscape as exc:
            return DeleteResult(error=str(exc))

        def run(store: FileStore) -> DeleteResult:
            victims = list(targets)
            # 逐个：两种底层的列举一次都只认一个前缀
            for fp in prefixes:
                for rels, _ in store.pages(fp, recursive=True):
                    victims += [FilePath(fp.area, rel) for rel in rels]
            if victims:
                store.remove(victims)
            return DeleteResult()

        return await self._routed(run, refuse=lambda msg: DeleteResult(error=msg))

    def _delete_target(self, path: str, recursive: bool) -> FilePath:
        if not recursive:
            return self.gate.resolve(path)
        return self.gate.resolve_prefix(path if path.endswith("/") else f"{path}/")

    @staticmethod
    def _delete(fp: FilePath, path: str, recursive: bool, store: FileStore) -> DeleteResult:
        if not recursive:
            if store.size(fp) is None:
                return DeleteResult(error=f"File '{path}' not found")
            store.remove([fp])
            return DeleteResult(path=path)
        victims = [
            FilePath(fp.area, rel) for files, _ in store.pages(fp, recursive=True) for rel in files
        ]
        if not victims:
            return DeleteResult(error=f"Nothing to delete under '{path}'")
        store.remove(victims)
        return DeleteResult(path=path)


def is_hidden(rel_path: str) -> bool:
    return any(seg.startswith(".") for seg in rel_path.split("/") if seg)


def _matches(rel_path: str, pattern: str) -> bool:
    if pattern.startswith("**/"):
        return fnmatch.fnmatch(posixpath.basename(rel_path), pattern[3:]) or fnmatch.fnmatch(
            rel_path, pattern
        )
    return fnmatch.fnmatch(rel_path, pattern)
