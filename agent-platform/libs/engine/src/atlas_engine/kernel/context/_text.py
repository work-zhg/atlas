from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import BaseMessage

from atlas_engine.kernel.tokens import weigh

logger = logging.getLogger(__name__)

SUMMARY_PREFIX = "【以下是早期对话的摘要】\n"


def text_of(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                for key in ("text", "content", "input"):
                    if key in block:
                        parts.append(str(block[key]))
        return "".join(parts)
    return str(content)


def plain_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "\n".join(
        str(b.get("text", "")) if isinstance(b, dict) else str(b)
        for b in content or []
        if isinstance(b, str) or (isinstance(b, dict) and b.get("type") == "text")
    )


def estimate_tokens(messages: Sequence[BaseMessage]) -> int:
    total = 0.0
    for m in messages:
        total += weigh(text_of(m))
        for call in getattr(m, "tool_calls", None) or []:
            total += weigh(json.dumps(call.get("args") or {}, ensure_ascii=False, default=str))
    return int(total)


def emit(payload: dict[str, Any]) -> None:
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()(payload)
    except Exception:
        logger.debug("无 stream writer，跳过 %s 事件", payload.get("kind"))
