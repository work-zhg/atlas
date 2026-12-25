from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from atlas_engine.kernel.context._text import SUMMARY_PREFIX, estimate_tokens, text_of
from atlas_engine.kernel.tokens import estimate_text

__all__ = ["Composition", "ContextBudget", "Level", "TokenMeter", "composition", "effective_window"]


class Level(IntEnum):
    NORMAL = 0
    CLEAR = 1
    COMPACT = 2
    WARN = 3


@dataclass
class TokenMeter:
    overhead_tokens: int = 0

    def measure(self, messages: Sequence[BaseMessage]) -> tuple[int, str]:
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            usage = getattr(m, "usage_metadata", None) if isinstance(m, AIMessage) else None
            if usage and usage.get("input_tokens"):
                base = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
                return base + estimate_tokens(messages[i + 1 :]), "usage"
        return estimate_tokens(messages) + self.overhead_tokens, "estimate"


def effective_window(context_window: int, max_output_tokens: int) -> int:
    return max(1, context_window - min(max_output_tokens, 20_000))


class ContextBudget:
    def __init__(
        self,
        *,
        context_window: int,
        compact_ratio: float,
        max_output_tokens: int = 0,
        clear_ratio: float | None = None,
        warn_ratio: float | None = None,
        window_assumed: bool = False,
    ) -> None:
        self.window = context_window
        self.window_assumed = window_assumed
        self.effective = effective_window(context_window, max_output_tokens)
        self.compact_at = int(self.effective * compact_ratio)
        self.clear_at = int(self.effective * clear_ratio) if clear_ratio else None
        self.warn_at = int(self.effective * warn_ratio) if warn_ratio else None
        self._meter = TokenMeter()

    def observe_overhead(self, tokens: int) -> None:
        self._meter.overhead_tokens = tokens

    def measure(self, messages: Sequence[BaseMessage]) -> tuple[int, str]:
        return self._meter.measure(messages)

    def tokens(self, messages: Sequence[BaseMessage]) -> int:
        return self._meter.measure(messages)[0]

    def reached(self, level: Level, tokens: int) -> bool:
        if level is Level.COMPACT:
            return tokens > self.compact_at
        if level is Level.CLEAR:
            return self.clear_at is not None and tokens >= self.clear_at
        if level is Level.WARN:
            return self.warn_at is not None and tokens >= self.warn_at
        return True

    def level(self, tokens: int) -> Level:
        return max((lv for lv in Level if self.reached(lv, tokens)), default=Level.NORMAL)

    def thresholds(self) -> dict[str, int | None]:
        return {"clear": self.clear_at, "compact": self.compact_at, "warn": self.warn_at}


@dataclass
class Composition:
    system: int = 0
    tools: int = 0
    summary: int = 0
    conversation: int = 0
    tool_results: int = 0
    attachments: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(self.__dict__)

    @property
    def total(self) -> int:
        return sum(self.__dict__.values())


def composition(
    *,
    system_text: str,
    tools: Sequence[Any],
    messages: Sequence[BaseMessage],
    attachment_tokens: int,
) -> Composition:
    c = Composition(system=estimate_text(system_text), attachments=attachment_tokens)
    for t in tools:
        try:
            from langchain_core.utils.function_calling import convert_to_openai_tool

            schema = t if isinstance(t, dict) else convert_to_openai_tool(t)
            c.tools += estimate_text(json.dumps(schema, ensure_ascii=False, default=str))
        except Exception:
            c.tools += estimate_text(str(getattr(t, "description", "")))
    for m in messages:
        n = estimate_tokens([m])
        if isinstance(m, ToolMessage):
            c.tool_results += n
        elif isinstance(m, AIMessage) and text_of(m).startswith(SUMMARY_PREFIX):
            c.summary += n
        else:
            c.conversation += n
    return c
