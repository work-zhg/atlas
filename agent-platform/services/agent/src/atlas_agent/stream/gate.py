from __future__ import annotations

import logging
from types import TracebackType

logger = logging.getLogger(__name__)

__all__ = ["StreamGate", "StreamsBusy"]


class StreamsBusy(RuntimeError):
    pass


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

    def admit(self) -> None:
        self._check()

    def _check(self) -> None:
        if self._draining:
            raise StreamsBusy("本实例正在停机，请重连")
        if self._active >= self._limit:
            logger.warning("SSE 连接已达上限 %d，拒绝新订阅", self._limit)
            msg = f"并发事件流连接已达上限（{self._limit}），请稍后重试"
            raise StreamsBusy(msg)

    def __enter__(self) -> StreamGate:
        self._check()
        self._active += 1
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._active -= 1

    def guard(self, generator):
        async def wrapped():
            with self:
                try:
                    async for item in generator:
                        yield item
                        if self._draining:
                            yield "retry: 1000\n\n"
                            return
                finally:
                    if hasattr(generator, "aclose"):
                        await generator.aclose()

        return wrapped()
