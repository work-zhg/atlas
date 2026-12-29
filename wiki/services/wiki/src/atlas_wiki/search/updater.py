from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import timedelta
from itertools import batched
from uuid import UUID

from atlas_base import SYSTEM_BUSY, utcnow
from atlas_servicekit import Sessions

from ..content import ContentService, TextExtractor, kind_of
from ..errors import WikiError
from ..params import Limiter, Limits
from ..preview import PreviewService
from ..repo import TreeEntry
from .repository import DocumentRepository, Extracted, IndexRepository

__all__ = ["IndexUpdater"]

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=5)
RETRY_AFTER = timedelta(minutes=1)
BATCH = 20


class IndexUpdater:
    def __init__(
        self, sessions: Sessions, content: ContentService, preview: PreviewService, limits: Limiter
    ) -> None:
        self._sessions = sessions
        self._content = content
        self._preview = preview
        self._limits = limits

    async def run(self, project: UUID) -> None:
        async with self._sessions() as session:
            index = await IndexRepository(session).lease(project, utcnow() + LEASE)
            target = index.wanted_commit if index is not None else None
            first = index is not None and index.indexed_commit is None
            await session.commit()
        if target is None:
            return
        try:
            changed = await self._bring_to(project, target)
        except Exception as exc:
            if not isinstance(exc, WikiError):
                logger.exception("更新项目 %s 的搜索没成", project)
            reason = exc.message if isinstance(exc, WikiError) else SYSTEM_BUSY
            async with self._sessions() as session:
                await IndexRepository(session).failed(project, reason, utcnow() + RETRY_AFTER)
                await session.commit()
            return
        if not first:
            await self._preview.warm(project, target, changed)

    async def _bring_to(self, project: UUID, commit: str) -> list[TreeEntry]:
        tree = await self._content.tree(project, commit)
        limits = await self._limits.load()
        async with self._sessions() as session:
            known = await DocumentRepository(session).blobs(project)
        shown = {e.path: e for e in tree.shown()}
        changed = [e for path, e in shown.items() if known.get(path) != e.blob_id]
        # 逐个：一批一批提取，写完一批就放掉，几千个文件不会同时在内存里
        for some in batched(changed, BATCH, strict=False):
            files = await self._extract(project, commit, some, limits)
            async with self._sessions() as session:
                await DocumentRepository(session).upsert(project, files)
                await IndexRepository(session).renew(project, LEASE)
                await session.commit()
        async with self._sessions() as session:
            await DocumentRepository(session).drop(project, known.keys() - shown.keys())
            await IndexRepository(session).done(project, commit)
            await session.commit()
        return changed

    async def _extract(
        self, project: UUID, commit: str, entries: Sequence[TreeEntry], limits: Limits
    ) -> list[Extracted]:
        out = []
        # 逐个：代码仓库一次只能读一个文件；同时读几个会把内存撑大
        for entry in entries:
            body, whole = "", False
            if entry.size <= limits.index_bytes and TextExtractor.readable(kind_of(entry.path)):
                text = await self._content.text(project, commit, entry)
                body, whole = text[: limits.index_chars], len(text) <= limits.index_chars
            out.append(await asyncio.to_thread(Extracted.of, entry, body, whole))
        return out
