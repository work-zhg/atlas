from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.ledger import (
    NOTICE_ADDED,
    NOTICE_REMOVED,
    Entry,
    EntryKind,
    ToolDefinition,
)
from atlas_engine.contracts.model import ModelRequest

__all__ = ["PROTOCOL_BLOCKS", "Notice", "Section", "note_text", "sections", "spoken_blocks"]

PROTOCOL_BLOCKS = frozenset({"text", "tool_use", "image"})

_NOTE_HEAD = "（以下为 Atlas 平台附加的说明，不是用户说的话，也不是工具的结果）"


@dataclass(frozen=True)
class Notice:
    blocks: Sequence[dict[str, Any]]

    @property
    def added(self) -> tuple[ToolDefinition, ...]:
        return tuple(
            ToolDefinition.from_json(tool)
            for block in self.blocks
            if block.get("type") == NOTICE_ADDED
            for tool in block.get("tools") or []
        )

    @property
    def removed(self) -> tuple[str, ...]:
        return tuple(
            str(name)
            for block in self.blocks
            if block.get("type") == NOTICE_REMOVED
            for name in block.get("tools") or []
        )


@dataclass
class Section:
    reply: Entry | None = None
    entries: list[Entry] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)
    inline: bool = False


def sections(request: ModelRequest, *, inline: bool) -> list[Section]:
    out: list[Section] = []
    for entry in request.entries:
        if entry.kind is EntryKind.REPLY:
            out.append(Section(reply=entry))
            continue
        if not out or out[-1].reply is not None:
            out.append(Section())
        if entry.kind is EntryKind.NOTICE and inline and out[-1].entries:
            out[-1].inline = True
            out[-1].notices.append(Notice(entry.content))
            continue
        if out[-1].notices:
            out[-1].entries.extend(_folded(out[-1].notices))
            out[-1].notices, out[-1].inline = [], False
        out[-1].entries.append(entry)
    return out


def _folded(notices: Sequence[Notice]) -> list[Entry]:
    return [Entry(EntryKind.NOTICE, list(notice.blocks)) for notice in notices]


def note_text(blocks: Sequence[dict[str, Any]]) -> str:
    told = [_reminder(block) for block in blocks if block.get("text")]
    return "\n\n".join([_NOTE_HEAD, *told]) if told else ""


def _reminder(block: dict[str, Any]) -> str:
    name = block.get("name") or "note"
    return f'<system-reminder name="{name}">\n{block["text"]}\n</system-reminder>'


def spoken_blocks(entry: Entry, *, protocol: str, model: str) -> list[dict[str, Any]]:
    own = entry.protocol == protocol and entry.model == model
    return [
        block
        for block in entry.content
        if (own or block.get("type") in PROTOCOL_BLOCKS)
        and not (block.get("type") == "text" and not str(block.get("text") or "").strip())
    ]
