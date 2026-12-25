from __future__ import annotations

from collections.abc import Iterable, Sequence

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from atlas_engine.kernel.context._text import text_of

__all__ = ["CLEARED_PLACEHOLDER", "DEFAULT_CLEARABLE_TOOLS", "ResultClearing", "clear_plan"]

DEFAULT_CLEARABLE_TOOLS = frozenset(
    {
        "read_file",
        "search",
        "execute",
        "knowledge_list",
        "knowledge_search",
        "search_memory",
        "inspect_screenshot",
    }
)

CLEARED_PLACEHOLDER = "[旧的工具结果已清除以节省上下文；需要时请重新调用 {name} 获取]"


def _call_names(messages: Sequence[BaseMessage]) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in messages:
        for call in getattr(m, "tool_calls", None) or []:
            if call.get("id"):
                out[str(call["id"])] = str(call.get("name") or "")
    return out


def clear_plan(
    messages: Sequence[BaseMessage],
    *,
    clearable: Iterable[str],
    keep_recent: int,
) -> list[ToolMessage]:
    clearable = set(clearable)
    names = _call_names(messages)
    last_ai = max((i for i, m in enumerate(messages) if isinstance(m, AIMessage)), default=-1)
    candidates: list[ToolMessage] = []
    for i, m in enumerate(messages):
        if i > last_ai or not isinstance(m, ToolMessage) or not m.id:
            continue
        name = names.get(str(m.tool_call_id)) or (m.name or "")
        if name not in clearable:
            continue
        if text_of(m).startswith("[旧的工具结果已清除"):
            continue
        candidates.append(m)
    victims = candidates[: max(0, len(candidates) - keep_recent)]
    return [
        ToolMessage(
            content=CLEARED_PLACEHOLDER.format(
                name=names.get(str(m.tool_call_id)) or m.name or "该工具"
            ),
            tool_call_id=m.tool_call_id,
            name=m.name,
            id=m.id,
            status=getattr(m, "status", "success"),
        )
        for m in victims
    ]


class ResultClearing:
    def __init__(
        self,
        *,
        keep_recent: int = 5,
        clearable: Iterable[str] = DEFAULT_CLEARABLE_TOOLS,
        cache_expired: bool = False,
    ) -> None:
        self._keep_recent = keep_recent
        self._clearable = frozenset(clearable)
        self._idle = cache_expired

    def due(self, *, at_clear_level: bool) -> str | None:
        idle, self._idle = self._idle, False
        if at_clear_level:
            return "threshold"
        return "idle" if idle else None

    def plan(self, messages: Sequence[BaseMessage]) -> list[ToolMessage]:
        return clear_plan(messages, clearable=self._clearable, keep_recent=self._keep_recent)
