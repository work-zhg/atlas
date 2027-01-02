from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

__all__ = [
    "STAGE_FINISH",
    "STAGE_PREPARE",
    "STAGE_SANDBOX",
    "STAGE_SELECT",
    "CapabilityPool",
    "SelectionResult",
]

STAGE_PREPARE = "prepare"
STAGE_SELECT = "select"
STAGE_SANDBOX = "sandbox"
STAGE_FINISH = "finish"


@dataclass(frozen=True)
class SelectionResult:
    text: str
    event: Mapping[str, Any] = field(default_factory=dict)


class CapabilityPool(Protocol):
    @property
    def size(self) -> int: ...

    def prompt(self) -> str: ...

    def loaded(self) -> str: ...

    def hidden(self, tool: str) -> bool: ...

    def touch(self, tool: str) -> None: ...

    async def search(self, need: str) -> SelectionResult: ...

    async def claim(self, tool: str) -> SelectionResult: ...
