from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from atlas_base import background
from atlas_engine.contracts.events import EventType, TraceEvent

from ..redisx import BOT_NEWS_CONNECTIONS
from ..stream.relay import EventRelay

__all__ = ["Expected", "RunNews"]

logger = logging.getLogger(__name__)

_SETTLE_S = 0.3
_SLACK_S = 2.0
_STOP_S = 5.0


@dataclass(frozen=True)
class Expected:
    thread_id: UUID
    run_id: UUID
    since: str
    text_in_s: float | None

    def at_once(self, event: TraceEvent) -> bool:
        return event.type is EventType.RUN_SUSPENDED or (
            event.is_terminal and event.run_id == self.run_id
        )

    def text(self, event: TraceEvent) -> bool:
        return (
            self.text_in_s is not None
            and event.type is EventType.MESSAGE_DELTA
            and event.run_id == self.run_id
            and event.depth == 0
        )


class RunNews:
    def __init__(self, relay: EventRelay, wake: Callable[[UUID], Awaitable[None]]) -> None:
        self._relay = relay
        self._wake = wake
        self._waiting: dict[UUID, asyncio.Task[None]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._stopped = False

    def expect(self, key: UUID, expected: Expected, *, within_s: float) -> None:
        self.forget(key)
        if self._stopped or len(self._waiting) >= BOT_NEWS_CONNECTIONS:
            return
        task = asyncio.create_task(
            self._watch(key, expected, within_s + _SLACK_S),
            name=f"bot-news:{key}",
            context=contextvars.Context(),
        )
        self._waiting[key] = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def forget(self, key: UUID) -> None:
        task = self._waiting.pop(key, None)
        if task is not None:
            task.cancel()

    async def stop(self) -> None:
        self._stopped = True
        for key in list(self._waiting):
            self.forget(key)
        if self._tasks:
            _, late = await asyncio.wait(self._tasks, timeout=_STOP_S)
            for task in late:
                task.cancel()
            for task in late:
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    async def _watch(self, key: UUID, expected: Expected, within_s: float) -> None:
        with background("bot-news"):
            try:
                arrived = await self._arrives(expected, within_s)
            except Exception:
                logger.warning("机器人会话 %s 等不了新消息，改为到时间再看", key, exc_info=True)
                arrived = False
            if self._waiting.get(key) is asyncio.current_task():
                del self._waiting[key]
            if arrived:
                try:
                    await self._wake(key)
                except Exception:
                    logger.exception("机器人会话 %s 有新消息，但没能往前走", key)

    async def _arrives(self, expected: Expected, within_s: float) -> bool:
        clock = asyncio.get_running_loop().time
        text_at = clock() + (expected.text_in_s or 0.0)
        until = clock() + within_s
        at, text = expected.since, False
        while (left := until - clock()) > 0:
            at, events = await self._relay.wait_after(
                expected.thread_id, at, block_ms=max(1, int(left * 1000))
            )
            if any(expected.at_once(e) for e in events):
                return True
            if not text and any(expected.text(e) for e in events):
                text = True
                until = min(until, max(text_at, clock() + _SETTLE_S))
        return text
