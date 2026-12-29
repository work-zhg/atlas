from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from atlas_base import SOURCE_LOCALE

from .models import ProcessNode

__all__ = ["NodeWork", "WorkOrder"]


@dataclass(frozen=True)
class WorkOrder:
    node_name: str
    instructions: str
    round: int
    locale: str = SOURCE_LOCALE
    title: str = ""
    upstream: list[tuple[str, list[str]]] = field(default_factory=list)
    feedback: str | None = None
    materials: list[str] = field(default_factory=list)
    process_id: str = ""
    form_filled: list[tuple[str, str]] = field(default_factory=list)
    form_missing: list[str] = field(default_factory=list)
    form_editable: list[str] | None = None


class NodeWork(Protocol):
    async def kickoff(self, orders: Sequence[tuple[ProcessNode, WorkOrder]]) -> None: ...

    async def freeze(self, node: ProcessNode) -> None: ...

    async def stop(self, nodes: Sequence[ProcessNode]) -> None: ...
