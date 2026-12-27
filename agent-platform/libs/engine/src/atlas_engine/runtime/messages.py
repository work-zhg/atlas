from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolCall, ToolMessage

from atlas_engine.contracts.messages import (
    INTERRUPTED_RESULT,
    KIND_CHAT,
    KIND_TOOL_RESULT,
    StoredLike,
    StoredMessage,
    content_blocks,
    interrupted_block,
)
from atlas_engine.kernel.context import SUMMARY_PREFIX
from atlas_engine.kernel.context.images import IMAGE_SEEN_ONCE_HINT

__all__ = [
    "Transcript",
    "from_storage",
    "history_messages",
    "map_messages",
    "to_storage",
    "tool_result_text",
]

_PRESERVED_BLOCKS = frozenset({"text", "thinking", "redacted_thinking"})


def to_storage(
    messages: Sequence[BaseMessage], *, waiting: Collection[str] = ()
) -> list[StoredMessage]:
    return _seal_dangling_tool_calls(map_messages(messages), waiting)


def map_messages(messages: Sequence[BaseMessage]) -> list[StoredMessage]:
    out: list[StoredMessage] = []
    pending_results: list[dict[str, Any]] = []

    def flush_results() -> None:
        if pending_results:
            out.append(
                StoredMessage(role="user", kind=KIND_TOOL_RESULT, content=list(pending_results))
            )
            pending_results.clear()

    for message in messages:
        if isinstance(message, ToolMessage):
            pending_results.append(_tool_result_block(message))
            continue

        flush_results()

        if isinstance(message, AIMessage):
            blocks = _preserved_blocks(message.content)
            blocks.extend(_tool_use_block(call) for call in message.tool_calls or [])
            if blocks:
                out.append(StoredMessage(role="assistant", kind=KIND_CHAT, content=blocks))
        elif isinstance(message, HumanMessage):
            blocks = _preserved_blocks(message.content)
            if blocks:
                out.append(StoredMessage(role="user", kind=KIND_CHAT, content=blocks))

    flush_results()
    return out


def _seal_dangling_tool_calls(
    stored: list[StoredMessage], waiting: Collection[str] = ()
) -> list[StoredMessage]:
    out: list[StoredMessage] = []
    index = 0
    while index < len(stored):
        item = stored[index]
        out.append(item)
        index += 1

        wanted = [
            str(block.get("id") or "")
            for block in item.content
            if isinstance(block, dict) and block.get("type") == "tool_use"
        ]
        wanted = [call_id for call_id in wanted if call_id not in waiting]
        if item.role != "assistant" or not wanted:
            continue

        following = stored[index] if index < len(stored) else None
        if following is not None and following.kind == KIND_TOOL_RESULT:
            satisfied = {
                block.get("tool_use_id") for block in following.content if isinstance(block, dict)
            }
            missing = [call_id for call_id in wanted if call_id not in satisfied]
            if missing:
                stored[index] = StoredMessage(
                    role=following.role,
                    kind=following.kind,
                    content=[*following.content, *(interrupted_block(i) for i in missing)],
                )
            continue

        out.append(
            StoredMessage(
                role="user",
                kind=KIND_TOOL_RESULT,
                content=[interrupted_block(call_id) for call_id in wanted],
            )
        )
    return out


def _preserved_blocks(content: Any) -> list[dict[str, Any]]:
    return [
        dict(block) for block in content_blocks(content) if block.get("type") in _PRESERVED_BLOCKS
    ]


def _tool_use_block(call: ToolCall) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": call.get("id") or "",
        "name": call.get("name") or "",
        "input": call.get("args") or {},
    }


_MEDIA_NAMES = {"image": "图片", "audio": "音频", "video": "视频", "file": "文件"}


def _tool_result_block(message: ToolMessage) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": message.tool_call_id,
        "content": tool_result_text(message),
        "is_error": message.status == "error",
        "atlas_name": message.name or "",
    }


def tool_result_text(message: ToolMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("text") == IMAGE_SEEN_ONCE_HINT:
            continue
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        elif isinstance(block, dict):
            parts.append(_omitted_media(block, message))
    return "\n".join(p for p in parts if p)


def _omitted_media(block: dict[str, Any], message: ToolMessage) -> str:
    kind = str(block.get("type") or "")
    name = _MEDIA_NAMES.get(kind, kind)
    mime = block.get("mime_type")
    label = f"{name}（{mime}）" if mime else name
    path = message.additional_kwargs.get("read_file_path")
    if path:
        return f"[{label}没有存进历史：{path}。要看就重新 read_file]"
    return f"[{label}没有存进历史]"


def from_storage(rows: Sequence[StoredLike]) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    for row in rows:
        blocks = row.content if isinstance(row.content, list) else []
        kind = getattr(row, "kind", KIND_CHAT) or KIND_CHAT
        start = len(out)

        if kind == KIND_TOOL_RESULT:
            out.extend(_tool_messages(blocks))
        elif row.role == "assistant":
            if any(_says_something(b) for b in blocks):
                out.append(
                    AIMessage(
                        content=[b for b in blocks if _is_preserved(b)],
                        tool_calls=[_tool_call(b) for b in blocks if _is_type(b, "tool_use")],
                    )
                )
        else:
            out.append(HumanMessage(content=[b for b in blocks if _is_preserved(b)]))

        ref = getattr(row, "ref", None)
        if ref and len(out) > start:
            out[start].id = ref
    return out


def history_messages(
    rows: Sequence[StoredLike], *, summary: str | None = None
) -> list[BaseMessage]:
    messages = from_storage(rows)
    if summary:
        messages.insert(0, AIMessage(content=SUMMARY_PREFIX + summary))
    return messages


def _tool_messages(blocks: Sequence[Any]) -> list[ToolMessage]:
    out: list[ToolMessage] = []
    for block in blocks:
        if not _is_type(block, "tool_result"):
            continue
        out.append(
            ToolMessage(
                content=block.get("content") or "",
                tool_call_id=block.get("tool_use_id") or "",
                name=block.get("atlas_name") or None,
                status="error" if block.get("is_error") else "success",
            )
        )
    return out


def _tool_call(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "tool_call",
        "id": block.get("id") or "",
        "name": block.get("name") or "",
        "args": block.get("input") or {},
    }


def _is_type(block: Any, type_: str) -> bool:
    return isinstance(block, dict) and block.get("type") == type_


def _says_something(block: Any) -> bool:
    if _is_type(block, "text"):
        return bool(block.get("text"))
    return _is_type(block, "tool_use") or _is_preserved(block)


def _is_preserved(block: Any) -> bool:
    return isinstance(block, dict) and block.get("type") in _PRESERVED_BLOCKS


@dataclass
class Transcript:
    messages: list[BaseMessage] = field(default_factory=list)
    flushed: int = 0

    def extend(self, messages: Sequence[BaseMessage]) -> None:
        self.messages.extend(messages)

    def to_storage(self) -> list[StoredMessage]:
        return to_storage(self.messages)

    def pending_calls(self) -> set[str]:
        wanted: set[str] = set()
        for message in self.messages:
            if isinstance(message, AIMessage):
                wanted.update(str(c.get("id") or "") for c in message.tool_calls or [])
            elif isinstance(message, ToolMessage):
                wanted.discard(message.tool_call_id)
        return wanted

    def checkpoint_rows(self) -> list[StoredMessage]:
        fresh = self.messages[self.flushed :]
        if not fresh:
            return []
        if isinstance(fresh[-1], ToolMessage) and self.pending_calls():
            return []
        self.flushed = len(self.messages)
        return map_messages(fresh)

    def remaining_rows(self, *, waiting: Collection[str] = ()) -> list[StoredMessage]:
        fresh = list(self.messages[self.flushed :])
        earlier = {
            str(c.get("id") or "")
            for m in self.messages[: self.flushed]
            if isinstance(m, AIMessage)
            for c in m.tool_calls or []
        }
        for call_id in sorted((self.pending_calls() & earlier) - set(waiting)):
            fresh.append(
                ToolMessage(content=INTERRUPTED_RESULT, tool_call_id=call_id, status="error")
            )
        self.flushed = len(self.messages)
        return to_storage(fresh, waiting=waiting)

    def __bool__(self) -> bool:
        return bool(self.messages)
