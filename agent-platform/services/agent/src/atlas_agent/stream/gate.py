from __future__ import annotations

import logging
import resource
import weakref
from collections.abc import AsyncGenerator, AsyncIterator

from ..i18n import t

logger = logging.getLogger(__name__)

__all__ = ["StreamGate", "StreamSlot", "StreamsBusy", "affordable_streams"]

FILES_PER_STREAM = 2
FILES_FOR_THE_REST = 384


class StreamsBusy(RuntimeError):
    pass


def affordable_streams(wanted: int) -> int:
    files, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    if files == resource.RLIM_INFINITY:
        return wanted
    affordable = max(1, (files - FILES_FOR_THE_REST) // FILES_PER_STREAM)
    if affordable >= wanted:
        return wanted
    logger.warning(
        "SSE 连接上限配的是 %d，进程最多同时打开 %d 个文件，只够 %d 个，按 %d 个算",
        wanted,
        files,
        affordable,
        affordable,
    )
    return affordable


class StreamSlot:
    def __init__(self, gate: StreamGate) -> None:
        self.release = weakref.finalize(self, gate.leave)
        self.release.atexit = False


class StreamGate:
    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._active = 0
        self._draining = False

    @property
    def active(self) -> int:
        return self._active

    def drain(self) -> None:
        self._draining = True

    def enter(self) -> StreamSlot:
        if self._draining:
            raise StreamsBusy(t("stream.stopping"))
        if self._active >= self._limit:
            logger.warning("SSE 连接已达上限 %d，拒绝新订阅", self._limit)
            msg = t("stream.full", limit=self._limit)
            raise StreamsBusy(msg)
        self._active += 1
        return StreamSlot(self)

    def leave(self) -> None:
        self._active -= 1

    async def guard(self, slot: StreamSlot, frames: AsyncGenerator[str]) -> AsyncIterator[str]:
        try:
            async for item in frames:
                yield item
                if self._draining:
                    yield "retry: 1000\n\n"
                    return
        finally:
            slot.release()
            await frames.aclose()
