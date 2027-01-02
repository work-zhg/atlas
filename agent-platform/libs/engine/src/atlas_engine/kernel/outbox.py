from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Coroutine
from typing import Any

from atlas_engine.contracts.events import EventType
from atlas_engine.kernel.emit import emitting

__all__ = ["Outbox"]

type Sent = tuple[EventType, dict[str, Any]]


class Outbox:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[Sent | None] = asyncio.Queue()
        self._gone = False

    def emit(self, kind: EventType, data: dict[str, Any]) -> None:
        if not self._gone:
            self._queue.put_nowait((kind, data))

    async def drained(self) -> None:
        if not self._gone:
            await self._queue.join()

    async def stream(self, work: Coroutine[Any, Any, None]) -> AsyncGenerator[Sent]:
        with emitting(self.emit, self.drained):
            task = asyncio.create_task(work)
        task.add_done_callback(lambda _: self._queue.put_nowait(None))
        try:
            while (sent := await self._queue.get()) is not None:
                yield sent
                self._queue.task_done()
            self._queue.task_done()
            await task
        finally:
            self._gone = True
            self._release()
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def _release(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()
            self._queue.task_done()
