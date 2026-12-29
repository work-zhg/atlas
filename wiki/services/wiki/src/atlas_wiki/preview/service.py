from __future__ import annotations

import logging
from collections.abc import Sequence
from uuid import UUID

from atlas_lifecycle import Background

from ..content import ContentKeys, ContentService, FileKind, StoredFile, kind_of
from ..errors import NotFound, WikiError
from ..i18n import t
from ..locks import Locks
from ..params import Limiter, Limits
from ..repo import TreeEntry
from .model import Preview, PreviewState, View
from .previewers import (
    Converter,
    CsvReader,
    OfficePdf,
    Previewer,
    RawFile,
    SheetReader,
    Source,
    SourceText,
)

__all__ = ["PreviewService"]

logger = logging.getLogger(__name__)

_PDF = "converted.pdf"
_WAIT_S = 120.0


class PreviewService:
    def __init__(
        self,
        content: ContentService,
        converter: Converter,
        locks: Locks,
        limits: Limiter,
        background: Background,
    ) -> None:
        self._content = content
        self._locks = locks
        self._limits = limits
        self._background = background
        found: list[Previewer] = [
            SourceText(),
            RawFile(),
            CsvReader(),
            SheetReader(),
            OfficePdf(converter),
        ]
        self._previewers: dict[FileKind, Previewer] = {k: p for p in found for k in p.kinds}

    async def preview(self, project: UUID, commit: str, entry: TreeEntry) -> Preview:
        previewer = self._previewers.get(kind_of(entry.path))
        if previewer is None:
            return Preview(PreviewState.READY, View.NONE)
        limits = await self._limits.load()
        if entry.size > limits.file_bytes:
            most = limits.file_bytes // (1024 * 1024)
            return Preview.failed(previewer.view, t("preview.tooLarge", most=most))
        source = self._source(project, commit, entry)
        if not previewer.keep:
            return (await previewer.make(source, limits))[0]
        key = self._key(previewer, entry, limits)
        if (found := await self._content.store.get(key)) is not None:
            return Preview.load(found)
        if not previewer.slow:
            return await self._make(previewer, source, key, entry, limits)
        if not await previewer.ready():
            return Preview.failed(previewer.view, t("preview.unavailable"))
        self._start(previewer, source, key, entry, limits)
        return Preview.running(previewer.view)

    def _source(self, project: UUID, commit: str, entry: TreeEntry) -> Source:
        return Source(entry.path, entry.size, lambda: self._content.open(project, commit, entry))

    @staticmethod
    def _key(previewer: Previewer, entry: TreeEntry, limits: Limits) -> str:
        kind = kind_of(entry.path).value
        return ContentKeys.blob(entry.blob_id, f"{kind}-{previewer.key(limits)}.json")

    def _start(
        self, previewer: Previewer, source: Source, key: str, entry: TreeEntry, limits: Limits
    ) -> None:
        async def run() -> None:
            try:
                await self._make(previewer, source, key, entry, limits, wait_s=0.0)
            except WikiError as exc:
                logger.warning("%s 这次没转成：%s", entry.path, exc.message)

        self._background.spawn(run(), name="生成预览")

    async def _make(
        self,
        previewer: Previewer,
        source: Source,
        key: str,
        entry: TreeEntry,
        limits: Limits,
        *,
        wait_s: float = _WAIT_S,
    ) -> Preview:
        async with self._locks.hold(key, wait_s=wait_s) as held:
            if not held and previewer.slow:
                return Preview.running(previewer.view)
            if (found := await self._content.store.get(key)) is not None:
                return Preview.load(found)
            preview, converted = await previewer.make(source, limits)
            if converted is not None:
                await self._content.store.put(ContentKeys.blob(entry.blob_id, _PDF), converted)
            await self._content.store.put(key, preview.dump())
            return preview

    async def converted(self, entry: TreeEntry) -> StoredFile:
        found = await self._content.store.open(ContentKeys.blob(entry.blob_id, _PDF))
        if found is None:
            raise NotFound("PREVIEW_NOT_READY", t("preview.notReady"))
        return found

    async def warm(self, project: UUID, commit: str, entries: Sequence[TreeEntry]) -> None:
        limits = await self._limits.load()
        office = [
            (p, e)
            for e in entries
            if (p := self._previewers.get(kind_of(e.path))) is not None and p.slow
        ]
        if not office or len(office) > limits.warm_files:
            return
        # 逐个：最多几个文件，只是排进后台，转换另有名额
        for previewer, entry in office:
            if entry.size <= limits.file_bytes and await previewer.ready():
                key = self._key(previewer, entry, limits)
                self._start(previewer, self._source(project, commit, entry), key, entry, limits)
