from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from typing import Any, cast

from langchain_core.messages import BaseMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import Command

from atlas_engine.contracts import FilesystemProtocol
from atlas_engine.kernel.context._text import plain_text, text_of
from atlas_engine.kernel.middleware._fs_utils import (
    format_content_with_line_numbers,
    sanitize_tool_call_id,
)
from atlas_engine.kernel.tokens import chars_for, estimate_text

logger = logging.getLogger(__name__)

__all__ = ["INPUT_DIR", "NOT_OFFLOADED", "OFFLOAD_DIR", "ResultOffloader", "batch_overflow"]

OFFLOAD_DIR = "/large_tool_results"
INPUT_DIR = "/conversation_history"
NOT_OFFLOADED = frozenset({"read_file", "write_file", "edit_file", "delete"})
_OFFLOADED_TO = "offloaded_to"
_BATCH_CLIP_CHARS = 2_000


def batch_overflow(messages: Sequence[BaseMessage], cap_tokens: int) -> list[ToolMessage]:
    batch: list[ToolMessage] = []
    for m in reversed(messages):
        if not isinstance(m, ToolMessage):
            break
        batch.append(m)
    sizes = [(estimate_text(text_of(m)), m) for m in batch]
    total = sum(s for s, _ in sizes)
    picked: list[ToolMessage] = []
    for size, m in sorted(sizes, key=lambda x: -x[0]):
        if total <= cap_tokens:
            break
        picked.append(m)
        total -= size
    return picked


def _preview(text: str, *, head_lines: int = 5, tail_lines: int = 5) -> str:
    lines = text.splitlines()
    if len(lines) <= head_lines + tail_lines:
        return format_content_with_line_numbers([line[:1000] for line in lines], start_line=1)
    head = format_content_with_line_numbers(
        [line[:1000] for line in lines[:head_lines]], start_line=1
    )
    tail = format_content_with_line_numbers(
        [line[:1000] for line in lines[-tail_lines:]], start_line=len(lines) - tail_lines + 1
    )
    return f"{head}\n... [{len(lines) - head_lines - tail_lines} lines truncated] ...\n{tail}"


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.7), int(limit * 0.3)
    return f"{text[:head]}\n\n…[省略中间 {len(text) - head - tail} 字符]…\n\n{text[-tail:]}"


def _with_text(message: BaseMessage, text: str) -> str | list[Any]:
    if isinstance(message.content, str):
        return text
    media = [b for b in message.content_blocks if b["type"] != "text"]
    return [{"type": "text", "text": text}, *media] if media else text


class ResultOffloader:
    def __init__(
        self,
        *,
        store: FilesystemProtocol | None,
        single_limit_tokens: int = 32_000,
        batch_cap_tokens: int | None = None,
        input_limit_tokens: int = 80_000,
        offload_dir: str = OFFLOAD_DIR,
        input_dir: str = INPUT_DIR,
    ) -> None:
        self._store = store
        self._single_limit = single_limit_tokens
        self._batch_cap = batch_cap_tokens
        self._input_limit = input_limit_tokens
        self._offload_dir = offload_dir.rstrip("/")
        self._input_dir = input_dir.rstrip("/")

    async def on_result(
        self, result: ToolMessage | Command, *, tool_name: str
    ) -> ToolMessage | Command:
        if tool_name in NOT_OFFLOADED:
            return result
        if isinstance(result, ToolMessage):
            return await self._single(result)
        update = result.update if isinstance(result, Command) else None
        if not isinstance(update, dict):
            return result
        messages = update.get("messages") or []
        wrapped = (
            bool(messages)
            and isinstance(messages[0], RemoveMessage)
            and messages[0].id == REMOVE_ALL_MESSAGES
        )
        body = messages[1:] if wrapped else messages
        # 逐个：只有超长的才写，每条写自己的一个文件
        processed = [await self._single(m) if isinstance(m, ToolMessage) else m for m in body]
        new_messages = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *processed] if wrapped else processed
        return Command(
            goto=result.goto, graph=result.graph, update={**update, "messages": new_messages}
        )

    async def on_batch(self, messages: Sequence[BaseMessage]) -> list[ToolMessage]:
        if not self._batch_cap:
            return []
        out = []
        # 逐个：挑出来的就几条，每条写自己的一个文件
        for m in batch_overflow(messages, self._batch_cap):
            if not m.id:
                continue
            text = plain_text(m)
            path = await self._write(
                f"{self._offload_dir}/{sanitize_tool_call_id(str(m.tool_call_id))}", text
            )
            out.append(self._replace(m, text, path=path, subject="本批工具结果总量过大，此条",
                                     clip=_BATCH_CLIP_CHARS))  # fmt: skip
        return out

    async def on_input(self, messages: Sequence[BaseMessage]) -> HumanMessage | None:
        last = messages[-1] if messages else None
        if (
            not isinstance(last, HumanMessage)
            or not last.id
            or last.additional_kwargs.get(_OFFLOADED_TO)
        ):
            return None
        text = plain_text(last)
        if estimate_text(text) <= self._input_limit:
            return None
        path = await self._write(f"{self._input_dir}/{uuid.uuid4()}.md", text)
        if path is None:
            return None
        note = (f"[消息过长，全文已保存到 {path}，需要时用 read_file 分页读取（offset / limit）]\n"
                f"预览（开头和结尾）：\n{_preview(text)}")  # fmt: skip
        return last.model_copy(update={
            "content": _with_text(last, note),
            "additional_kwargs": {**last.additional_kwargs, _OFFLOADED_TO: path},
        })  # fmt: skip

    async def _single(self, message: ToolMessage) -> ToolMessage:
        text = plain_text(message)
        if estimate_text(text) <= self._single_limit:
            return message
        path = await self._write(
            f"{self._offload_dir}/{sanitize_tool_call_id(str(message.tool_call_id))}", text
        )
        return self._replace(message, text, path=path, subject="工具结果过大",
                             clip=chars_for(text, self._single_limit))  # fmt: skip

    async def _write(self, path: str, text: str) -> str | None:
        if self._store is None:
            return None
        try:
            result = await self._store.awrite(path, text)
        except Exception:
            logger.warning("外置 %s 失败，改为截断", path, exc_info=True)
            return None
        if result is None or result.error:
            logger.warning("外置 %s 失败，改为截断：%s", path, getattr(result, "error", None))
            return None
        return path

    @staticmethod
    def _replace(
        message: ToolMessage, text: str, *, path: str | None, subject: str, clip: int
    ) -> ToolMessage:
        if path is not None:
            body = (f"[{subject}，已外置] 完整内容已保存到 {path}，需要时用 read_file 分页读取（offset / limit）。\n"
                    f"预览（开头和结尾，中间省略的行标为 ... [N lines truncated] ...）：\n{_preview(text)}")  # fmt: skip
        else:
            body = f"[{subject}，已截断] 没能保存完整内容。\n{_clip(text, clip)}"
        return ToolMessage(
            content=cast("str | list[str | dict]", _with_text(message, body)),
            tool_call_id=message.tool_call_id,
            name=message.name,
            id=message.id,
            artifact=message.artifact,
            status=message.status,
            additional_kwargs=dict(message.additional_kwargs),
            response_metadata=dict(message.response_metadata),
        )
