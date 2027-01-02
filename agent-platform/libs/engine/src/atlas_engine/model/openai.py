from __future__ import annotations

import json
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
from atlas_engine.model.render import Notice, note_text, sections, spoken_blocks

__all__ = ["OpenAIAdapter"]

_NO_DOCUMENTS = "[{path} 是 PDF，这个模型不能直接看。用 execute 把里面的文字提取出来再读]"
_FAILED = "失败："
_IMAGES_OF = "上面工具结果里的图片："

_STOPS = {
    "stop": StopReason.END,
    "tool_calls": StopReason.TOOLS,
    "function_call": StopReason.TOOLS,
    "length": StopReason.MAX_OUTPUT,
    "content_filter": StopReason.REFUSED,
}

_THINKING = 0
_TEXT = 1
_CALLS = 2


class OpenAIAdapter:
    mark = "openai"
    path = "/v1/chat/completions"

    def headers(self, key: str, request: ModelRequest, settings: CallSettings) -> dict[str, str]:
        return {"authorization": f"Bearer {key}"}

    def body(self, request: ModelRequest, settings: CallSettings) -> dict[str, Any]:
        model = settings.traits.name
        messages: list[dict[str, Any]] = []
        late: list[ToolDefinition] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for section in sections(request, inline=False):
            if section.reply is not None:
                if message := self._reply(section.reply, model):
                    messages.append(message)
                continue
            said: list[dict[str, Any]] = []
            for entry in section.entries:
                if entry.kind is EntryKind.RESULTS:
                    messages.extend(_result(block) for block in entry.content)
                    said.extend(_pictures(entry))
                elif entry.kind is EntryKind.NOTICE:
                    late.extend(Notice(entry.content).added)
                    if text := note_text(entry.content):
                        said.append({"type": "text", "text": text})
                else:
                    said.extend(_content(entry.content))
            if said:
                messages.append({"role": "user", "content": _plain(said)})
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": settings.max_output,
            "stream": True,
            "stream_options": {"include_usage": True},
            "messages": messages,
        }
        tools = {tool.name: tool for tool in [*request.tools, *late]}
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": dict(tool.parameters),
                    },
                }
                for tool in tools.values()
            ]
        if settings.params:
            body["params"] = dict(settings.params)
        return body

    def reader(self) -> PieceReader:
        return _Reader()

    def category(self, body: Any) -> str | None:
        error = body.get("error") if isinstance(body, Mapping) else None
        code = error.get("code") if isinstance(error, Mapping) else None
        return str(code) if code else None

    def _reply(self, entry: Entry, model: str) -> dict[str, Any] | None:
        blocks = spoken_blocks(entry, protocol=self.mark, model=model)
        text = "".join(block["text"] for block in blocks if block.get("type") == "text")
        calls = [
            {
                "id": block["id"],
                "type": "function",
                "function": {
                    "name": block["name"],
                    "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False),
                },
            }
            for block in blocks
            if block.get("type") == "tool_use"
        ]
        if not text and not calls:
            return None
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = calls
        thought = "".join(
            str(block.get("thinking") or "") for block in blocks if block.get("type") == "thinking"
        )
        if thought:
            message["reasoning_content"] = thought
        return message


def _content(blocks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in blocks:
        if block.get("type") == "image":
            url = f"data:{block['media_type']};base64,{block['data']}"
            out.append({"type": "image_url", "image_url": {"url": url}})
        elif str(block.get("text") or "").strip():
            out.append({"type": "text", "text": block["text"]})
    return out


def _plain(parts: list[dict[str, Any]]) -> str | list[dict[str, Any]]:
    if all(part["type"] == "text" for part in parts):
        return "\n\n".join(part["text"] for part in parts)
    return parts


def _result(block: Mapping[str, Any]) -> dict[str, Any]:
    content = block.get("content") or ""
    text = (
        content
        if isinstance(content, str)
        else "\n".join(said for part in content if (said := _said(part)))
    )
    if block.get("is_error"):
        text = f"{_FAILED}{text}"
    return {"role": "tool", "tool_call_id": block["tool_use_id"], "content": text}


def _said(part: Mapping[str, Any]) -> str:
    if part.get("type") == "document":
        return _NO_DOCUMENTS.format(path=part.get("path") or "这个文件")
    return str(part.get("text") or "")


def _pictures(entry: Entry) -> list[dict[str, Any]]:
    images = [
        part
        for block in entry.content
        if isinstance(block.get("content"), list)
        for part in block["content"]
        if part.get("type") == "image"
    ]
    return [{"type": "text", "text": _IMAGES_OF}, *_content(images)] if images else []


class _Reader:
    def __init__(self) -> None:
        self._thought = ""
        self._slots: list[tuple[int | None, str]] = []
        self._usage = Usage()
        self._stop = ""
        self._model = ""

    def feed(self, event: SSEEvent) -> Sequence[Piece]:
        if event.done:
            return ()
        data = event.json()
        if not isinstance(data, Mapping):
            return ()
        if data.get("error"):
            raise StreamFailed(data)
        self._model = str(data.get("model") or self._model)
        if isinstance(data.get("usage"), Mapping):
            self._usage = _usage(data["usage"])
        pieces: list[Piece] = []
        for choice in (data.get("choices") or [])[:1]:
            delta = choice.get("delta") or {}
            if thought := delta.get("reasoning_content") or delta.get("reasoning"):
                self._thought += str(thought)
                pieces.append(ThinkingPiece(_THINKING, str(thought)))
            pieces.extend(
                TextPiece(_TEXT, str(delta[key]))
                for key in ("content", "refusal")
                if delta.get(key)
            )
            pieces.extend(self._call(call) for call in delta.get("tool_calls") or [])
            self._stop = str(choice.get("finish_reason") or self._stop)
        return pieces

    def close(self) -> Sequence[Piece]:
        if not self._thought:
            return ()
        return [BlockPiece(_THINKING, {"type": "thinking", "thinking": self._thought})]

    def ending(self) -> Ending:
        return Ending(_STOPS.get(self._stop), self._stop, self._usage, self._model)

    def _call(self, call: Mapping[str, Any]) -> CallPiece:
        function = call.get("function") or {}
        slot = self._slot(call.get("index"), str(call.get("id") or ""))
        return CallPiece(
            _CALLS + slot,
            str(call.get("id") or ""),
            str(function.get("name") or ""),
            str(function.get("arguments") or ""),
        )

    def _slot(self, index: int | None, call_id: str) -> int:
        for slot in range(len(self._slots) - 1, -1, -1):
            known_index, known_id = self._slots[slot]
            same_place = index is None or index == known_index
            if same_place and (not call_id or not known_id or call_id == known_id):
                self._slots[slot] = (known_index, known_id or call_id)
                return slot
        self._slots.append((index, call_id))
        return len(self._slots) - 1


def _usage(usage: Mapping[str, Any]) -> Usage:
    cached = count(usage, "prompt_tokens_details", "cached_tokens") or count(
        usage, "prompt_cache_hit_tokens"
    )
    return Usage(
        input_tokens=max(0, count(usage, "prompt_tokens") - cached),
        output_tokens=count(usage, "completion_tokens"),
        cache_read=cached,
        thinking_tokens=count(usage, "completion_tokens_details", "reasoning_tokens"),
    )
