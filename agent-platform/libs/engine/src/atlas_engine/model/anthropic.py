from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from atlas_base.sse import SSEEvent

from atlas_engine.contracts.ledger import Entry, EntryKind, ToolDefinition
from atlas_engine.contracts.model import (
    BlockPiece,
    CallPiece,
    ModelRequest,
    Piece,
    StopReason,
    TextPiece,
    ThinkingPiece,
    Usage,
)
from atlas_engine.model.adapter import CallSettings, Ending, PieceReader, StreamFailed, count
from atlas_engine.model.render import Notice, Section, note_text, sections, spoken_blocks

__all__ = ["AnthropicAdapter"]

logger = logging.getLogger(__name__)

_VERSION = "2023-06-01"
_INLINE_TOOLS_BETA = "inline-tools-2026-09-15"
_CACHE = {"type": "ephemeral"}
_DEFAULT_TTL = "5m"

_STOPS = {
    "end_turn": StopReason.END,
    "stop_sequence": StopReason.END,
    "tool_use": StopReason.TOOLS,
    "max_tokens": StopReason.MAX_OUTPUT,
    "model_context_window_exceeded": StopReason.WINDOW_FULL,
    "refusal": StopReason.REFUSED,
}


class AnthropicAdapter:
    mark = "anthropic"
    path = "/v1/messages"

    def headers(self, key: str, request: ModelRequest, settings: CallSettings) -> dict[str, str]:
        headers = {"x-api-key": key, "anthropic-version": _VERSION}
        if settings.traits.inline_tools:
            headers["anthropic-beta"] = _INLINE_TOOLS_BETA
        return headers

    def body(self, request: ModelRequest, settings: CallSettings) -> dict[str, Any]:
        traits = settings.traits
        messages: list[dict[str, Any]] = []
        late: list[ToolDefinition] = []
        for section in sections(request, inline=traits.inline_notes):
            if section.reply is not None:
                if blocks := self._reply(section.reply, traits.name):
                    messages.append({"role": "assistant", "content": blocks})
                continue
            content, folded = self._user(section)
            late.extend(folded)
            if content:
                messages.append({"role": "user", "content": content})
            if section.inline:
                blocks, apart = self._inline(section.notices, tools=traits.inline_tools)
                late.extend(apart)
                if blocks:
                    messages.append({"role": "system", "content": blocks})
        body: dict[str, Any] = {
            "model": traits.name,
            "max_tokens": settings.max_output,
            "stream": True,
            "messages": messages,
        }
        if request.system:
            body["system"] = [{"type": "text", "text": request.system}]
        if tools := [_definition(tool) for tool in _unique([*request.tools, *late])]:
            body["tools"] = tools
        if settings.params:
            body["params"] = dict(settings.params)
        if settings.cache:
            _mark_cache(body, settings.cache_ttl)
        return body

    def reader(self) -> PieceReader:
        return _Reader()

    def category(self, body: Any) -> str | None:
        error = body.get("error") if isinstance(body, Mapping) else None
        category = error.get("category") if isinstance(error, Mapping) else None
        return str(category) if category else None

    def _reply(self, entry: Entry, model: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for block in spoken_blocks(entry, protocol=self.mark, model=model):
            if block.get("type") == "tool_use":
                out.append(
                    {
                        "type": "tool_use",
                        "id": block["id"],
                        "name": block["name"],
                        "input": block.get("input") or {},
                    }
                )
            elif block.get("type") == "text":
                out.append({"type": "text", "text": block["text"]})
            else:
                out.append(block)
        return out if any(_speaks(block) for block in out) else []

    def _user(self, section: Section) -> tuple[list[dict[str, Any]], list[ToolDefinition]]:
        content: list[dict[str, Any]] = []
        late: list[ToolDefinition] = []
        for entry in section.entries:
            if entry.kind is EntryKind.RESULTS:
                content.extend(_result(block) for block in entry.content)
            elif entry.kind is EntryKind.NOTICE:
                late.extend(Notice(entry.content).added)
                if text := note_text(entry.content):
                    content.append({"type": "text", "text": text})
            else:
                content.extend(_content(entry.content))
        return content, late

    def _inline(
        self, notices: Sequence[Notice], *, tools: bool
    ) -> tuple[list[dict[str, Any]], list[ToolDefinition]]:
        blocks: list[dict[str, Any]] = []
        apart: list[ToolDefinition] = []
        for notice in notices:
            if text := note_text(notice.blocks):
                blocks.append({"type": "text", "text": text})
            if not tools:
                apart.extend(notice.added)
                continue
            blocks.extend(
                {
                    "type": "tool_addition",
                    "tool": {"type": "tool_definition", "definition": _definition(tool)},
                }
                for tool in notice.added
            )
            blocks.extend(
                {"type": "tool_removal", "tool": {"type": "tool_reference", "name": name}}
                for name in notice.removed
            )
        return blocks, apart


def _speaks(block: Mapping[str, Any]) -> bool:
    return block.get("type") not in ("thinking", "redacted_thinking")


def _unique(tools: Sequence[ToolDefinition]) -> list[ToolDefinition]:
    return list({tool.name: tool for tool in tools}.values())


def _definition(tool: ToolDefinition) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": dict(tool.parameters),
    }


def _content(blocks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in blocks:
        if block.get("type") in ("image", "document"):
            source = {"type": "base64", "media_type": block["media_type"], "data": block["data"]}
            out.append({"type": block["type"], "source": source})
        elif str(block.get("text") or "").strip():
            said = {"type": "text", "text": block["text"]}
            out.append({**said, "cache_control": _CACHE} if block.get("cache") else said)
    return out


def _result(block: Mapping[str, Any]) -> dict[str, Any]:
    content = block.get("content") or ""
    result: dict[str, Any] = {
        "type": "tool_result",
        "tool_use_id": block["tool_use_id"],
        "content": content if isinstance(content, str) else _content(content),
    }
    if block.get("is_error"):
        result["is_error"] = True
    return result


def _mark_cache(body: dict[str, Any], ttl: str) -> None:
    mark = _CACHE if ttl == _DEFAULT_TTL else {**_CACHE, "ttl": ttl}
    if body.get("system"):
        body["system"][-1]["cache_control"] = mark
    elif body.get("tools"):
        body["tools"][-1]["cache_control"] = mark
    asked = [message for message in body["messages"] if message["role"] == "user"]
    for message in asked:
        message["content"] = [
            {**block, "cache_control": mark} if "cache_control" in block else block
            for block in message["content"]
        ]
    for message in asked[-2:]:
        message["content"][-1] = {**message["content"][-1], "cache_control": mark}


class _Reader:
    def __init__(self) -> None:
        self._raw: dict[int, dict[str, Any]] = {}
        self._usage: dict[str, int] = {}
        self._stop = ""
        self._model = ""
        self._finished = False

    def feed(self, event: SSEEvent) -> Sequence[Piece]:
        data = event.json()
        if not isinstance(data, Mapping):
            return ()
        index = count(data, "index")
        match data.get("type") or event.event:
            case "message_start":
                message = data.get("message") or {}
                self._model = str(message.get("model") or "")
                self._count(message.get("usage"))
            case "content_block_start":
                return self._open(index, dict(data.get("content_block") or {}))
            case "content_block_delta":
                return self._delta(index, data.get("delta") or {})
            case "content_block_stop":
                return self._sealed(index)
            case "message_delta":
                self._stop = str((data.get("delta") or {}).get("stop_reason") or self._stop)
                self._count(data.get("usage"))
            case "message_stop":
                self._finished = True
            case "error":
                raise StreamFailed(data)
        return ()

    def close(self) -> Sequence[Piece]:
        return ()

    def ending(self) -> Ending:
        usage = Usage(
            input_tokens=self._usage.get("input_tokens", 0),
            output_tokens=self._usage.get("output_tokens", 0),
            cache_read=self._usage.get("cache_read_input_tokens", 0),
            cache_creation=self._usage.get("cache_creation_input_tokens", 0),
            thinking_tokens=self._usage.get("thinking_tokens", 0),
        )
        stop = _STOPS.get(self._stop) if self._finished else None
        return Ending(stop, self._stop, usage, self._model)

    def _open(self, index: int, block: dict[str, Any]) -> Sequence[Piece]:
        match block.get("type"):
            case "text":
                return [TextPiece(index, block["text"])] if block.get("text") else ()
            case "tool_use":
                given = json.dumps(block["input"], ensure_ascii=False) if block.get("input") else ""
                return [
                    CallPiece(
                        index, str(block.get("id") or ""), str(block.get("name") or ""), given
                    )
                ]
            case "thinking":
                self._raw[index] = {**block, "thinking": block.get("thinking") or ""}
                return ()
            case "redacted_thinking":
                return [BlockPiece(index, block)]
            case kind:
                logger.warning("模型的回答里有不认识的内容块：%s", kind)
                self._raw[index] = block
                return ()

    def _delta(self, index: int, delta: Mapping[str, Any]) -> Sequence[Piece]:
        match delta.get("type"):
            case "text_delta":
                return [TextPiece(index, str(delta.get("text") or ""))]
            case "input_json_delta":
                return [CallPiece(index, args=str(delta.get("partial_json") or ""))]
            case "thinking_delta":
                block = self._raw.setdefault(index, {"type": "thinking", "thinking": ""})
                block["thinking"] += str(delta.get("thinking") or "")
                return [ThinkingPiece(index, str(delta.get("thinking") or ""))]
            case "signature_delta":
                block = self._raw.setdefault(index, {"type": "thinking", "thinking": ""})
                block["signature"] = block.get("signature", "") + str(delta.get("signature") or "")
                return [BlockPiece(index, dict(block))]
        return ()

    def _sealed(self, index: int) -> Sequence[Piece]:
        block = self._raw.get(index)
        return [BlockPiece(index, dict(block))] if block is not None else ()

    def _count(self, usage: Any) -> None:
        if not isinstance(usage, Mapping):
            return
        self._usage.update({k: v for k in usage if (v := count(usage, k))})
        if thinking := count(usage, "output_tokens_details", "thinking_tokens"):
            self._usage["thinking_tokens"] = thinking
