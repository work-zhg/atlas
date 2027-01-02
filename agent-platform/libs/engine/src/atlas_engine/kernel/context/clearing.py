from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

from atlas_engine.contracts.calls import Outcome
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.tool_names import INSPECT_SCREENSHOT
from atlas_engine.kernel.measure import result_text
from atlas_engine.kernel.tokens import estimate_text

__all__ = ["CLEARED_PLACEHOLDER", "DEFAULT_CLEARABLE_TOOLS", "ResultClearing"]

DEFAULT_CLEARABLE_TOOLS = frozenset(
    {
        "read_file",
        "search",
        "execute",
        "knowledge_list",
        "knowledge_search",
        "search_memory",
        INSPECT_SCREENSHOT,
    }
)

CLEARED_PLACEHOLDER = "[旧的工具结果已清除以节省上下文；需要时请重新调用 {name} 获取]"
_PLACEHOLDER_TOKENS = 30


class ResultClearing:
    def __init__(
        self, *, keep_recent: int = 5, clearable: Collection[str] = DEFAULT_CLEARABLE_TOOLS
    ) -> None:
        self._keep_recent = keep_recent
        self._clearable = frozenset(clearable)

    def plan(self, entries: Sequence[Entry]) -> tuple[dict[str, str], int]:
        last = max(
            (i for i, entry in enumerate(entries) if entry.kind is EntryKind.REPLY), default=-1
        )
        found = list(self._candidates(entries[: max(last, 0)]))
        old = found[: max(0, len(found) - self._keep_recent)]
        cleared = {call_id: CLEARED_PLACEHOLDER.format(name=name) for call_id, name, _ in old}
        return cleared, sum(size - _PLACEHOLDER_TOKENS for _, _, size in old)

    def _candidates(self, entries: Iterable[Entry]) -> Iterable[tuple[str, str, int]]:
        for entry in entries:
            if entry.kind is not EntryKind.RESULTS:
                continue
            for block in entry.content:
                name = str(block.get("atlas_name") or "")
                size = estimate_text(result_text(block))
                known = block.get("outcome") != Outcome.UNKNOWN
                if name in self._clearable and known and size > _PLACEHOLDER_TOKENS:
                    yield str(block["tool_use_id"]), name, size
