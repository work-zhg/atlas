from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

__all__ = ["Stopped", "unless_stopped"]


class Stopped(Exception):
    pass


async def unless_stopped[T](work: Coroutine[Any, Any, T], stop: asyncio.Event) -> T:
    if stop.is_set():
        work.close()
        raise Stopped
    task = asyncio.create_task(work)
    stopping = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait({task, stopping}, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            return task.result()
        raise Stopped
    finally:
        stopping.cancel()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
