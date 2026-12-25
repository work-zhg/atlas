from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

__all__ = ["IMAGE_PLACEHOLDER", "IMAGE_PLACEHOLDER_NO_PATH", "IMAGE_SEEN_ONCE_HINT", "ImageLimit"]

IMAGE_PLACEHOLDER = "[图片已移出上下文：{path}。要再看，用 inspect_screenshot 问，或 read_file 重新读]"
IMAGE_PLACEHOLDER_NO_PATH = "[图片已移出上下文]"

IMAGE_SEEN_ONCE_HINT = (
    "[这张图只在你这一次回复时可见，下一步起换成路径占位：要用的位置、数值、判断现在就写进回复的文字里。"
    "之后要再看，用 inspect_screenshot 问，或 read_file 重新读]"
)


def _has_image(message: BaseMessage) -> bool:
    return any(block.get("type") == "image" for block in message.content_blocks)


class ImageLimit:
    def __init__(self, *, keep: int = 2) -> None:
        if keep < 0:
            raise ValueError("keep 不能是负数")
        self._keep = keep

    def plan(self, messages: Sequence[BaseMessage]) -> list[ToolMessage]:
        last_ai = max((i for i, m in enumerate(messages) if isinstance(m, AIMessage)), default=-1)
        holders = [
            (i, m)
            for i, m in enumerate(messages)
            if isinstance(m, ToolMessage) and m.id and _has_image(m)
        ]
        stale = holders[: max(0, len(holders) - self._keep)]
        return [self._without_images(m) for i, m in stale if i < last_ai]

    def _without_images(self, message: ToolMessage) -> ToolMessage:
        path = message.additional_kwargs.get("read_file_path")
        note = IMAGE_PLACEHOLDER.format(path=path) if path else IMAGE_PLACEHOLDER_NO_PATH
        blocks: list[Any] = [
            {"type": "text", "text": note} if block.get("type") == "image" else block
            for block in message.content_blocks
            if block.get("text") != IMAGE_SEEN_ONCE_HINT
        ]
        return ToolMessage(
            content=blocks,
            tool_call_id=message.tool_call_id,
            name=message.name,
            id=message.id,
            status=message.status,
            additional_kwargs=message.additional_kwargs,
        )
