from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

__all__ = [
    "DENIED_REASON",
    "INTERRUPTED_RESULT",
    "KIND_CHAT",
    "KIND_TOOL_RESULT",
    "StoredLike",
    "StoredMessage",
    "answered_calls",
    "content_blocks",
    "dangling_calls",
    "interrupted_block",
    "unknown_results",
]

DENIED_REASON = "denied_reason"

KIND_CHAT = "chat"

KIND_TOOL_RESULT = "tool_result"


class StoredLike(Protocol):
    @property
    def role(self) -> str: ...
    @property
    def kind(self) -> str: ...
    @property
    def content(self) -> Any: ...


@dataclass(frozen=True)
class StoredMessage:
    role: str
    kind: str
    content: list[dict[str, Any]]
    ref: str | None = None


INTERRUPTED_RESULT = "工具执行被中断，结果未知（上一轮未正常结束）。"

_TAKEOVER_RESULT = (
    "执行这个工具的服务实例中途退出，工具是否已执行、执行到哪一步都未知。"
    "请先检查当前状态，再决定是否重试。"
)


def interrupted_block(call_id: str, text: str = INTERRUPTED_RESULT) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": call_id,
        "content": text,
        "is_error": True,
        "atlas_name": "",
    }


def content_blocks(content: Any) -> list[dict[str, Any]]:
    items = content if isinstance(content, list) else [content]
    blocks: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            blocks.append(item)
        elif isinstance(item, str) and item:
            blocks.append({"type": "text", "text": item})
    return blocks


def _is_type(block: Any, type_: str) -> bool:
    return isinstance(block, dict) and block.get("type") == type_


def dangling_calls(rows: Sequence[StoredLike]) -> list[tuple[str, str]]:
    wanted: list[tuple[str, str]] = []
    answered: set[str] = set()
    for row in rows:
        blocks = row.content if isinstance(row.content, list) else []
        kind = getattr(row, "kind", KIND_CHAT) or KIND_CHAT
        if kind == KIND_TOOL_RESULT:
            answered.update(str(b.get("tool_use_id") or "") for b in blocks if isinstance(b, dict))
        elif row.role == "assistant":
            wanted = [
                (str(b.get("id") or ""), str(b.get("name") or ""))
                for b in blocks
                if _is_type(b, "tool_use")
            ]
            answered = set()
        else:
            wanted, answered = [], set()
    return [(call_id, name) for call_id, name in wanted if call_id not in answered]


def unknown_results(call_ids: Sequence[str]) -> StoredMessage:
    return StoredMessage(
        role="user",
        kind=KIND_TOOL_RESULT,
        content=[interrupted_block(call_id, _TAKEOVER_RESULT) for call_id in call_ids],
    )


def answered_calls(rows: Sequence[StoredLike]) -> set[str]:
    answered: set[str] = set()
    for row in rows:
        kind = getattr(row, "kind", KIND_CHAT) or KIND_CHAT
        if kind == KIND_TOOL_RESULT and isinstance(row.content, list):
            answered.update(
                str(b.get("tool_use_id") or "") for b in row.content if _is_type(b, "tool_result")
            )
    return answered
