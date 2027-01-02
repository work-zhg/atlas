from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from atlas_engine.contracts.ledger import Blocks, Entry, ToolDefinition, text_of
from atlas_engine.kernel.tokens import weigh

__all__ = ["estimate_definition", "estimate_definitions", "estimate_entries", "result_text"]

_IMAGE_TOKENS = 1_600


def estimate_entries(entries: Iterable[Entry]) -> int:
    return int(sum(_weigh(entry.content) for entry in entries))


def estimate_definitions(tools: Sequence[ToolDefinition]) -> int:
    return int(sum(weigh(_dumped(tool.to_json())) for tool in tools))


def estimate_definition(name: str, description: str, parameters: Mapping[str, Any]) -> int:
    return estimate_definitions([ToolDefinition(name, description, parameters)])


def result_text(block: dict[str, Any]) -> str:
    content = block.get("content") or ""
    return content if isinstance(content, str) else text_of(content)


def _weigh(blocks: Blocks) -> float:
    total = 0.0
    for block in blocks:
        match block.get("type"):
            case "image":
                total += _IMAGE_TOKENS
            case "tool_use":
                total += weigh(_dumped(block.get("input") or {}))
            case "tool_result":
                content = block.get("content") or ""
                total += weigh(content) if isinstance(content, str) else _weigh(content)
            case "tools_added":
                total += weigh(_dumped(block.get("tools") or []))
            case _:
                total += weigh(str(block.get("text") or block.get("thinking") or ""))
    return total


def _dumped(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
