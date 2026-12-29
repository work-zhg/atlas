from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.messages import BaseMessage

from atlas_engine.contracts.messages import StoredLike
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from atlas_engine.runtime.messages import history_messages
from atlas_engine.runtime.models import complete
from atlas_engine.runtime.translator import extract_text

__all__ = ["Summarizer", "render_conversation"]

logger = logging.getLogger(__name__)

_PROMPT = """把下面这段对话压缩成结构化摘要，供后续对话作为上下文使用。后续的你只能看到这份摘要
（加上最近几轮原文），所以凡是继续工作需要的信息都必须写进来。

先在 <analysis> 标签里按时间顺序梳理对话、检查有没有遗漏，然后在 <summary> 标签里输出摘要，
包含以下八段，缺一不可（某段确实没有内容就写「无」）：

1. 用户的原始目标与硬约束
2. 已确认的关键事实与数据 —— **必须带来源**（文件路径、命令输出、检索结果）
3. 已做出的决定，以及**已排除的方案和排除理由**
4. 涉及的文件、命令与关键片段（路径、函数名、关键代码或配置原文）
5. 遇到的错误与修复方式 —— **尤其是用户的纠正与反馈**
6. 全部用户消息，包括「用户（回答提问）」那几条（逐条列出，不含工具结果；可略去寒暄）
7. 未完成的事项
8. 当前正在做什么，以及下一步（必须与用户最近的明确请求一致，不要擅自开启新方向）

用这段对话使用的语言写。不要复述寒暄，不要写"这段对话讨论了……"这类开场白，直接给内容。

对话：
{conversation}"""


def _extract_summary(text: str) -> str:
    import re

    if (m := re.search(r"<summary>(.*?)(?:</summary>|$)", text, re.S)) and m.group(1).strip():
        return m.group(1).strip()
    body = re.sub(r"</?summary>", "", text)
    rest = re.sub(r"<analysis>.*?(?:</analysis>|$)", "", body, flags=re.S).strip()
    if rest:
        return rest
    return re.sub(r"</?analysis>", "", body).strip()


_PER_MESSAGE_LIMIT = 2_000


def render_conversation(messages: Sequence[BaseMessage]) -> str:
    lines: list[str] = []
    for message in messages:
        text = extract_text(message.content)
        lines.append(f"[{_role_of(message)}] {text[:_PER_MESSAGE_LIMIT]}")
    return "\n".join(lines)


def _role_of(message: BaseMessage) -> str:
    if message.type == "tool" and getattr(message, "name", None) == ASK_USER_QUESTION:
        return "用户（回答提问）"
    return {"human": "用户", "ai": "助手", "tool": "工具返回"}.get(message.type, message.type)


class Summarizer:
    def __init__(
        self,
        build_model: Callable[[ModelSpec], Any],
        *,
        model: str,
        provider: str = "anthropic",
    ) -> None:
        self._build_model = build_model
        self._model = model
        self._provider = provider

    @property
    def model(self) -> str:
        return self._model

    async def __call__(self, messages: Sequence[BaseMessage], *, focus: str = "") -> str:
        chat = self._build_model(
            ModelSpec(
                model=self._model,
                provider=self._provider,  # type: ignore[arg-type]
                max_output_tokens=8192,
            )
        )
        prompt = _PROMPT.format(conversation=render_conversation(messages))
        if focus.strip():
            prompt += f"\n\n用户特别要求在摘要里保留：{focus.strip()[:2000]}"
        result = await complete(chat, prompt)
        text = _extract_summary(result.text)
        if not text:
            logger.warning(
                "摘要为空：model=%s stop=%s raw_len=%d",
                self._model,
                result.stop_reason,
                len(result.text),
            )
            raise ValueError("摘要为空")
        return text

    async def summarize_history(
        self, rows: Sequence[StoredLike], *, summary: str | None = None, focus: str = ""
    ) -> str:
        return await self(history_messages(rows, summary=summary), focus=focus)
