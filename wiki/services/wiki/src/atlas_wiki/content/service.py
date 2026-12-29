from __future__ import annotations

import asyncio
import tempfile
from collections.abc import Awaitable, Callable
from uuid import UUID

from atlas_base import utcnow

from ..i18n import t
from ..locks import Locks
from ..params import Limiter
from ..repo import Change, HeadResult, RepoFault, RepoHost, TreeEntry, repo_error
from .kinds import kind_of
from .store import ContentKeys, ContentStore, StoredFile
from .text import TextExtractor
from .tree import Head, Tree

__all__ = ["ContentService"]

RAW = "raw"
_IN_MEMORY = 1024 * 1024
_WAIT_S = 120.0


class ContentService:
    def __init__(self, host: RepoHost, store: ContentStore, locks: Locks, limits: Limiter) -> None:
        self._host = host
        self.store = store
        self._locks = locks
        self._limits = limits

    async def head(self, project: UUID, known: Head | None) -> Head:
        try:
            now = (await self._host.heads([project]))[project]
        except Exception:
            if known is None:
                raise
            now = HeadResult(fault=RepoFault.UNREACHABLE)
        if now.fault is None:
            return Head(now.commit, utcnow())
        if known is None or now.fault is not RepoFault.UNREACHABLE:
            raise repo_error(now.fault)
        return Head(known.commit_id, known.at, stale=True)

    async def tree(self, project: UUID, commit_id: str) -> Tree:
        async def fetch() -> bytes:
            entries = await self._host.tree(project, commit_id)
            limit = (await self._limits.load()).files
            if len(entries) > limit:
                raise repo_error(
                    RepoFault.TOO_LARGE, t("repo.tooManyFiles", count=len(entries), limit=limit)
                )
            return Tree(commit_id, entries).dump()

        return Tree.load(commit_id, await self._once(ContentKeys.tree(project, commit_id), fetch))

    async def _once(self, key: str, make: Callable[[], Awaitable[bytes]]) -> bytes:
        found = await self.store.get(key)
        if found is not None:
            return found
        async with self._locks.hold(key, wait_s=_WAIT_S):
            found = await self.store.get(key)
            if found is None:
                found = await make()
                await self.store.put(key, found)
            return found

    async def open(self, project: UUID, commit_id: str, entry: TreeEntry) -> StoredFile:
        key = ContentKeys.blob(entry.blob_id, RAW)
        found = await self.store.open(key)
        if found is not None:
            return found
        async with self._locks.hold(key, wait_s=_WAIT_S):
            if await self.store.size(key) is None:
                await self._fetch(project, commit_id, entry, key)
        found = await self.store.open(key)
        if found is None:
            raise repo_error(RepoFault.UNREACHABLE)
        return found

    async def _fetch(self, project: UUID, commit_id: str, entry: TreeEntry, key: str) -> None:
        with tempfile.SpooledTemporaryFile(max_size=_IN_MEMORY) as spool:
            async with self._host.read(project, commit_id, entry.path) as stream:
                async for chunk in stream.chunks:
                    await asyncio.to_thread(spool.write, chunk)
            spool.seek(0)
            await self.store.put(key, spool)

    async def read(self, project: UUID, commit_id: str, entry: TreeEntry) -> bytes:
        found = await self.open(project, commit_id, entry)
        return b"".join([chunk async for chunk in found.chunks])

    async def text(self, project: UUID, commit_id: str, entry: TreeEntry) -> str:
        kind = kind_of(entry.path)
        if not TextExtractor.readable(kind):
            return ""

        async def extract() -> bytes:
            data = await self.read(project, commit_id, entry)
            text = await asyncio.to_thread(TextExtractor.extract, kind, entry.path, data)
            return text.encode()

        if kind.plain:
            return (await extract()).decode()
        key = ContentKeys.blob(entry.blob_id, f"{kind.value}.txt")
        return (await self._once(key, extract)).decode()

    async def changed(self, project: UUID, old: str, new: str) -> list[Change]:
        return await self._host.changes(project, old, new)
