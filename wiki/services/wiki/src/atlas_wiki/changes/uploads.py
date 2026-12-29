from __future__ import annotations

import asyncio
import hashlib
import re
import tempfile
from collections.abc import AsyncIterator, Collection, Sequence
from uuid import UUID

from atlas_base import uuid7

from ..access import Caller
from ..content import ContentKeys, ContentService, StoredFile, Tree
from ..errors import NotFound
from ..i18n import t
from ..params import Limiter
from ..repo import FileWrite, RepoHost
from .large import ATTRIBUTES, LARGE_BYTES, LargeRules, pointer
from .model import Staged
from .policy import FilePolicy

__all__ = ["Uploads"]

_IN_MEMORY = 1024 * 1024
_ID = re.compile(r"^[0-9a-f]{32}\.(\d{1,12})\.([0-9a-f]{64})$")


class Uploads:
    def __init__(self, content: ContentService, host: RepoHost, limits: Limiter) -> None:
        self._content = content
        self._host = host
        self._limits = limits

    async def stage(self, caller: Caller, name: str, chunks: AsyncIterator[bytes]) -> Staged:
        name = FilePolicy.name(name)
        limits = await self._limits.load()
        digest, size = hashlib.sha256(), 0
        with tempfile.SpooledTemporaryFile(max_size=_IN_MEMORY) as spool:
            async for chunk in chunks:
                size += len(chunk)
                FilePolicy.size(name, size, limits)
                digest.update(chunk)
                await asyncio.to_thread(spool.write, chunk)
            spool.seek(0)
            staged = f"{uuid7().hex}.{size}.{digest.hexdigest()}"
            await self._content.store.put(ContentKeys.staged(caller.auth_uid, staged), spool)
        return Staged(staged, name, size)

    async def store_large(
        self, caller: Caller, project: UUID, tree: Tree, files: Sequence[tuple[str, str]]
    ) -> set[str]:
        rules = await self._rules(project, tree)
        large = [s for path, s in files if rules.covers(path) or self.size_of(s) > LARGE_BYTES]
        # 逐个：一个文件传完再传下一个，几个大文件不会同时占着内存和带宽
        for staged in large:
            await self._store(caller, project, staged)
        return set(large)

    async def _store(self, caller: Caller, project: UUID, staged: str) -> None:
        size, sha256 = self._parsed(staged)
        found = await self._open(caller, staged)
        await self._host.store_large(project, sha256, size, found.chunks)

    async def _open(self, caller: Caller, staged: str) -> StoredFile:
        found = await self._content.store.open(ContentKeys.staged(caller.auth_uid, staged))
        if found is None:
            raise _gone()
        return found

    async def writes(
        self,
        caller: Caller,
        project: UUID,
        tree: Tree,
        files: Sequence[tuple[str, str]],
        stored: Collection[str],
    ) -> list[FileWrite]:
        rules = await self._rules(project, tree)
        out: list[FileWrite] = []
        extra: list[str] = []
        # 逐个：小文件一个一个读进来；大文件排队前都存好了，规则刚改过的才在这里补存
        for path, staged in files:
            covered = rules.covers(path)
            if covered and staged not in stored:
                await self._store(caller, project, staged)
            if covered or staged in stored:
                size, sha256 = self._parsed(staged)
                content = pointer(sha256, size)
            else:
                found = await self._open(caller, staged)
                content = b"".join([chunk async for chunk in found.chunks])
            if staged in stored and not covered:
                extra.append(path)
            before = tree.find(path)
            out.append(FileWrite(path, content, before.blob_id if before is not None else None))
        if extra:
            now = tree.find(ATTRIBUTES)
            text = rules.with_paths(extra).encode()
            out.append(FileWrite(ATTRIBUTES, text, now.blob_id if now is not None else None))
        return out

    async def _rules(self, project: UUID, tree: Tree) -> LargeRules:
        entry = tree.find(ATTRIBUTES)
        if entry is None:
            return LargeRules.parse("")
        data = await self._content.read(project, tree.commit_id, entry)
        return LargeRules.parse(data.decode(errors="replace"))

    @staticmethod
    def _parsed(staged: str) -> tuple[int, str]:
        m = _ID.match(staged)
        if m is None:
            raise _gone()
        return int(m[1]), m[2]

    @classmethod
    def size_of(cls, staged: str) -> int:
        return cls._parsed(staged)[0]

    async def drop(self, caller: Caller, staged: Sequence[str]) -> None:
        # 逐个：临时文件一次最多几十个，漏删的由每天的清理接着删
        for one in staged:
            self._parsed(one)
            await self._content.store.delete(ContentKeys.staged(caller.auth_uid, one))


def _gone() -> NotFound:
    return NotFound("UPLOAD_NOT_FOUND", t("file.uploadExpired"))
