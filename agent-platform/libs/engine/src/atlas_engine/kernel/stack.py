from __future__ import annotations

from collections.abc import Iterable
from enum import IntEnum
from typing import Any


class Slot(IntEnum):
    SUSPEND = 1
    ASK = 2
    CAPABILITY = 3
    PERMISSION = 4
    CONTEXT = 5
    TOOLS = 6
    LIMITS = 7
    SUBAGENTS = 8


class MiddlewareStack:
    def __init__(self) -> None:
        self._entries: list[tuple[Slot, int, Any]] = []

    def add(self, slot: Slot, middleware: Any) -> MiddlewareStack:
        self._entries.append((slot, len(self._entries), middleware))
        return self

    def extend(self, slot: Slot, middlewares: Iterable[Any]) -> MiddlewareStack:
        for middleware in middlewares:
            self.add(slot, middleware)
        return self

    def merge(self, other: MiddlewareStack) -> MiddlewareStack:
        for slot, _, middleware in sorted(other._entries, key=lambda e: e[1]):
            self.add(slot, middleware)
        return self

    def ordered(self) -> list[Any]:
        return [m for _, _, m in sorted(self._entries, key=lambda e: (e[0], e[1]))]
