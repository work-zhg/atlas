from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from atlas_engine.contracts.ledger import Entry, EntryKind, Opening
from atlas_engine.contracts.model import Usage
from atlas_engine.kernel.context.blocks import is_summary
from atlas_engine.kernel.measure import estimate_definitions, estimate_entries
from atlas_engine.kernel.tokens import estimate_text

__all__ = ["CONTEXT_STATE", "ContextBudget", "Level", "Measure", "composition"]

CONTEXT_STATE = "context"
_OUTPUT_RESERVE = 20_000


class Level(IntEnum):
    NORMAL = 0
    CLEAR = 1
    COMPACT = 2


@dataclass(frozen=True)
class Measure:
    tokens: int
    basis: str


class ContextBudget:
    def __init__(
        self,
        *,
        window: int,
        clear_ratio: float,
        compact_ratio: float,
        target_ratio: float,
        max_output: int = 0,
        assumed: bool = False,
    ) -> None:
        self.window = window
        self.assumed = assumed
        self.effective = max(1, window - min(max_output, _OUTPUT_RESERVE))
        self.clear_at = int(self.effective * clear_ratio)
        self.compact_at = int(self.effective * compact_ratio)
        self.target = int(self.effective * target_ratio)

    def measure(
        self, entries: Sequence[Entry], opening: Opening, state: Mapping[str, Any]
    ) -> Measure:
        known = int((state.get(CONTEXT_STATE) or {}).get("tokens") or 0)
        last = max(
            (i for i, entry in enumerate(entries) if entry.kind is EntryKind.REPLY), default=-1
        )
        if known and last >= 0:
            return Measure(known + estimate_entries(entries[last + 1 :]), "usage")
        return Measure(estimate_entries(entries) + _overhead(opening), "estimate")

    def level(self, tokens: int) -> Level:
        if tokens > self.compact_at:
            return Level.COMPACT
        return Level.CLEAR if tokens >= self.clear_at else Level.NORMAL

    def thresholds(self) -> dict[str, int]:
        return {"clear": self.clear_at, "compact": self.compact_at}

    @staticmethod
    def known(usage: Usage) -> dict[str, Any]:
        return {CONTEXT_STATE: {"tokens": usage.context} if usage.prompt else {}}


def _overhead(opening: Opening) -> int:
    return estimate_text(opening.system) + estimate_definitions(opening.tools)


def composition(entries: Sequence[Entry], opening: Opening) -> dict[str, int]:
    parts = {
        "system": estimate_text(opening.system),
        "tools": estimate_definitions(opening.tools),
        "summary": 0,
        "conversation": 0,
        "tool_results": 0,
        "attachments": 0,
    }
    for entry in entries:
        if entry.kind is EntryKind.RESULTS:
            key = "tool_results"
        elif entry.kind is EntryKind.NOTICE:
            key = "summary" if is_summary(entry) else "attachments"
        else:
            key = "conversation"
        parts[key] += estimate_entries([entry])
    return parts
