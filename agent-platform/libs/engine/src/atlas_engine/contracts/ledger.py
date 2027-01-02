from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

__all__ = [
    "NOTICE_ADDED",
    "NOTICE_REMOVED",
    "REWRITE_COMPACT",
    "REWRITE_INPUTS",
    "REWRITE_RESULTS",
    "Blocks",
    "Entry",
    "EntryKind",
    "Opening",
    "ToolDefinition",
    "content_blocks",
    "text_of",
]

type Blocks = list[dict[str, Any]]


class EntryKind(StrEnum):
    USER = "user"
    REPLY = "reply"
    RESULTS = "results"
    NOTICE = "notice"
    REWRITE = "rewrite"


NOTICE_ADDED = "tools_added"
NOTICE_REMOVED = "tools_removed"

REWRITE_COMPACT = "compact"
REWRITE_RESULTS = "results"
REWRITE_INPUTS = "inputs"


@dataclass(frozen=True)
class Entry:
    kind: EntryKind
    content: Blocks
    seq: int = 0
    protocol: str = ""
    model: str = ""
    run_id: str = ""

    def at(self, seq: int) -> Entry:
        return replace(self, seq=seq)

    @property
    def text(self) -> str:
        return text_of(self.content)

    def to_json(self) -> dict[str, Any]:
        kept: dict[str, Any] = {"kind": self.kind.value, "content": self.content}
        for name in ("protocol", "model"):
            if value := getattr(self, name):
                kept[name] = value
        return kept

    @classmethod
    def from_json(cls, data: Mapping[str, Any], *, seq: int = 0) -> Entry:
        return cls(
            EntryKind(data["kind"]),
            list(data.get("content") or []),
            seq=seq,
            protocol=str(data.get("protocol") or ""),
            model=str(data.get("model") or ""),
        )


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: Mapping[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": dict(self.parameters),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> ToolDefinition:
        return cls(
            str(data["name"]), str(data.get("description") or ""), data.get("parameters") or {}
        )


@dataclass(frozen=True)
class Opening:
    system: str
    tools: tuple[ToolDefinition, ...] = ()
    model: str = ""
    protocol: str = ""
    version: str = ""
    told: Mapping[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "system": self.system,
            "tools": [tool.to_json() for tool in self.tools],
            "model": self.model,
            "protocol": self.protocol,
            "version": self.version,
            "told": dict(self.told),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Opening:
        return cls(
            system=str(data.get("system") or ""),
            tools=tuple(ToolDefinition.from_json(t) for t in data.get("tools") or []),
            model=str(data.get("model") or ""),
            protocol=str(data.get("protocol") or ""),
            version=str(data.get("version") or ""),
            told=dict(data.get("told") or {}),
        )


def content_blocks(content: Any) -> Blocks:
    items: Sequence[Any] = content if isinstance(content, list) else [content]
    blocks: Blocks = []
    for item in items:
        if isinstance(item, dict):
            blocks.append(item)
        elif isinstance(item, str) and item:
            blocks.append({"type": "text", "text": item})
    return blocks


def text_of(content: Any) -> str:
    return "".join(
        block["text"]
        for block in content_blocks(content)
        if block.get("type") == "text" and isinstance(block.get("text"), str)
    )
