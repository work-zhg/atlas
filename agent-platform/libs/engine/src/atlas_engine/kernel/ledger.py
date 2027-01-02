from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from atlas_engine.contracts.calls import CallResult, Outcome, calls_in
from atlas_engine.contracts.ledger import (
    NOTICE_ADDED,
    NOTICE_REMOVED,
    REWRITE_COMPACT,
    REWRITE_INPUTS,
    REWRITE_RESULTS,
    Blocks,
    Entry,
    EntryKind,
    Opening,
    ToolDefinition,
)

__all__ = [
    "IMAGE_PLACEHOLDER",
    "IMAGE_PLACEHOLDER_NO_PATH",
    "MISSING_RESULT",
    "LedgerView",
    "without_data",
    "without_image_data",
]

IMAGE_PLACEHOLDER = (
    "[图片已移出上下文：{path}。要再看，用 inspect_screenshot 问，或 read_file 重新读]"
)
IMAGE_PLACEHOLDER_NO_PATH = "[图片已移出上下文]"
DOCUMENT_PLACEHOLDER = "[文件已移出上下文：{path}。要再看，用 read_file 重新读]"

_MEDIA = ("image", "document")
MISSING_RESULT = "没有找到这张单子的结果，不知道做没做成。请先检查当前状态，再决定是否重试。"


class LedgerView:
    def __init__(
        self, entries: Sequence[Entry], opening: Opening | None = None, *, vision: bool = True
    ) -> None:
        self._opening = opening
        self._vision = vision
        self._compact: dict[str, Any] = {}
        self._results: dict[str, str] = {}
        self._inputs: dict[str, str] = {}
        self._kept: list[Entry] = []
        for entry in entries:
            if entry.kind is EntryKind.REWRITE:
                self._rewrite(entry)
            else:
                self._kept.append(entry)

    @property
    def shortened(self) -> frozenset[str]:
        return frozenset(self._inputs)

    @property
    def compacted_to(self) -> int:
        return int(self._compact.get("to") or 0)

    def render(self) -> list[Entry]:
        upto = self.compacted_to
        kept = [
            *(Entry.from_json(item, seq=upto) for item in self._compact.get("entries") or []),
            *(entry for entry in self._kept if not upto or entry.seq == 0 or entry.seq > upto),
        ]
        last_reply = max(
            (i for i, entry in enumerate(kept) if entry.kind is EntryKind.REPLY), default=-1
        )
        out: list[Entry] = []
        for index, entry in enumerate(kept):
            out.append(self._shown(entry, seen=index < last_reply))
            if entry.kind is EntryKind.REPLY:
                after = kept[index + 1] if index + 1 < len(kept) else None
                if (filled := _missing(entry, after)) is not None:
                    if after is not None and after.kind is EntryKind.RESULTS:
                        kept[index + 1] = filled
                    else:
                        out.append(filled)
        return out

    def told(self) -> dict[str, str]:
        known = dict(self._opening.told) if self._opening else {}
        for block in self._notes():
            if block.get("name") and block.get("key") is not None:
                known[str(block["name"])] = str(block["key"])
        return known

    def tools(self) -> dict[str, ToolDefinition]:
        known = {tool.name: tool for tool in self._opening.tools} if self._opening else {}
        for block in self._notes():
            if block.get("type") == NOTICE_ADDED:
                added = (ToolDefinition.from_json(tool) for tool in block.get("tools") or [])
                known.update({tool.name: tool for tool in added})
            elif block.get("type") == NOTICE_REMOVED:
                for name in block.get("tools") or []:
                    known.pop(str(name), None)
        return known

    def _notes(self) -> Iterable[dict[str, Any]]:
        for entry in self.render():
            if entry.kind is EntryKind.NOTICE:
                yield from entry.content

    def _rewrite(self, entry: Entry) -> None:
        for block in entry.content:
            match block.get("type"):
                case kind if kind == REWRITE_COMPACT:
                    self._compact = block
                case kind if kind == REWRITE_RESULTS:
                    self._results.update(block.get("results") or {})
                case kind if kind == REWRITE_INPUTS:
                    self._inputs.update(block.get("inputs") or {})

    def _shown(self, entry: Entry, *, seen: bool) -> Entry:
        if entry.kind is EntryKind.USER and (preview := self._inputs.get(str(entry.seq))):
            media = [block for block in entry.content if block.get("type") != "text"]
            return replace(entry, content=[{"type": "text", "text": preview}, *media])
        if entry.kind is not EntryKind.RESULTS:
            return entry
        return replace(entry, content=[self._result(block, seen=seen) for block in entry.content])

    def _result(self, block: dict[str, Any], *, seen: bool) -> dict[str, Any]:
        if (placeholder := self._results.get(str(block.get("tool_use_id")))) is not None:
            return {**block, "content": placeholder}
        content = block.get("content")
        if not isinstance(content, list):
            return block
        return {**block, "content": _plain_images(content, all_of_them=seen or not self._vision)}


def _plain_images(content: Blocks, *, all_of_them: bool) -> Blocks:
    gone = [
        block
        for block in content
        if block.get("type") in _MEDIA and (all_of_them or not block.get("data"))
    ]
    if not gone:
        return content
    return [
        {"type": "text", "text": _placeholder(block)} if block in gone else block
        for block in content
        if not block.get("seen_once")
    ]


def _placeholder(block: Mapping[str, Any]) -> str:
    path = block.get("path")
    if path and block.get("type") == "document":
        return DOCUMENT_PLACEHOLDER.format(path=path)
    return IMAGE_PLACEHOLDER.format(path=path) if path else IMAGE_PLACEHOLDER_NO_PATH


def _missing(reply: Entry, after: Entry | None) -> Entry | None:
    calls = calls_in(reply.content)
    if not calls:
        return None
    answered = after.content if after is not None and after.kind is EntryKind.RESULTS else []
    known = {str(block.get("tool_use_id")) for block in answered}
    missing = [
        CallResult(call.id, call.name, MISSING_RESULT, Outcome.UNKNOWN).to_block()
        for call in calls
        if call.id not in known
    ]
    if not missing:
        return None
    return Entry(
        EntryKind.RESULTS, [*answered, *missing], seq=after.seq if answered and after else 0
    )


def without_image_data(entry: Entry) -> Entry:
    if entry.kind is not EntryKind.RESULTS:
        return entry
    content = [
        {**block, "content": without_data(block["content"])}
        if isinstance(block.get("content"), list)
        else block
        for block in entry.content
    ]
    return replace(entry, content=content)


def without_data(blocks: Blocks) -> Blocks:
    return [
        {k: v for k, v in block.items() if k != "data"} if block.get("type") in _MEDIA else block
        for block in blocks
    ]
