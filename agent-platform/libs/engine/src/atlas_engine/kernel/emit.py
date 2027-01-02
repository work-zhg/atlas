from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from atlas_engine.contracts.events import EventType

__all__ = ["Emitter", "delivered", "emit", "emitting", "stage"]

type Emitter = Callable[[EventType, dict[str, Any]], None]

type Drained = Callable[[], Awaitable[None]]

_EMITTER: ContextVar[Emitter | None] = ContextVar("atlas_emitter", default=None)
_DRAINED: ContextVar[Drained | None] = ContextVar("atlas_drained", default=None)


def emit(kind: EventType, data: dict[str, Any]) -> None:
    if (emitter := _EMITTER.get()) is not None:
        emitter(kind, data)


async def delivered() -> None:
    if (drained := _DRAINED.get()) is not None:
        await drained()


@contextmanager
def emitting(emitter: Emitter, drained: Drained | None = None) -> Iterator[None]:
    token, waiting = _EMITTER.set(emitter), _DRAINED.set(drained)
    try:
        yield
    finally:
        _EMITTER.reset(token)
        _DRAINED.reset(waiting)


@contextmanager
def stage(name: str, **about: Any) -> Iterator[dict[str, Any]]:
    began = time.monotonic()
    emit(EventType.STAGE_STARTED, {"stage": name, **about})
    done: dict[str, Any] = {}
    try:
        yield done
    finally:
        spent = int((time.monotonic() - began) * 1000)
        emit(EventType.STAGE_COMPLETED, {"stage": name, "duration_ms": spent, **done})
