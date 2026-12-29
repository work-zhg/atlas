from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from atlas_engine.contracts import LimitExceeded
from atlas_engine.i18n import t
from atlas_engine.kernel.context._text import emit
from atlas_engine.kernel.context.reminders import Reminders

logger = logging.getLogger(__name__)

CIRCUIT_THRESHOLD = 3

CIRCUIT_OPEN_RESULT = "该工具已连续失败 {n} 次，已被停用。请改用其他方式完成任务，不要再调用它。"


WARN_RATIO = 0.8

_STEPS_WARNING = (
    "已用 {used}/{limit} 步（每次调用模型算一步），快到上限了，到了会直接中断。请尽快收尾：先把已经"
    "完成的结果整理好告诉用户；没做完的说明卡在哪、需要用户决定什么。不要再做没把握的重复尝试。"
)
_TOKENS_WARNING = (
    "这一轮已用 {used}/{limit} tokens（不含缓存命中），快到上限了，到了会直接中断。请尽快收尾：先把"
    "已经完成的结果整理好告诉用户；没做完的说明卡在哪、需要用户决定什么。不要再做没把握的重复尝试。"
)


def billable_tokens(usage: Any) -> int:
    if not isinstance(usage, dict):
        return 0
    details = usage.get("input_token_details") or {}
    cached = details.get("cache_read") if isinstance(details, dict) else 0
    total = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    return max(0, total - int(cached or 0))


class RunBudgetMiddleware(AgentMiddleware):
    def __init__(
        self, *, max_steps: int, max_tokens: int | None = None, prior_tokens: int = 0
    ) -> None:
        super().__init__()
        self._max_steps = max_steps
        self._max_tokens = max_tokens
        self._used = 0
        self._tokens = prior_tokens

    @property
    def steps_used(self) -> int:
        return self._used

    @property
    def tokens_used(self) -> int:
        return self._tokens

    async def abefore_model(self, state: Any, runtime: Any = None) -> dict[str, Any] | None:
        self._used += 1
        if self._used > self._max_steps:
            raise LimitExceeded(
                t("limit.steps", max_steps=self._max_steps),
                max_steps=self._max_steps,
                steps_used=self._used,
            )
        if self._max_tokens is not None and self._tokens > self._max_tokens:
            raise LimitExceeded(
                t("limit.tokens", tokens=self._tokens, max_tokens=self._max_tokens),
                total_tokens=self._tokens,
                max_total_tokens=self._max_tokens,
            )
        emit({"kind": "usage.delta", "steps": 1})
        return None

    async def awrap_model_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        response = await handler(Reminders.attach(request, self._warnings()))
        message = _last_ai(response)
        if message is not None:
            self._tokens += billable_tokens(message.usage_metadata)
        return response

    def _warnings(self) -> list[tuple[str, str]]:
        notes = []
        if self._used >= self._max_steps * WARN_RATIO:
            notes.append(
                ("step_budget", _STEPS_WARNING.format(used=self._used, limit=self._max_steps))
            )
        if self._max_tokens is not None and self._tokens >= self._max_tokens * WARN_RATIO:
            notes.append(
                ("token_budget", _TOKENS_WARNING.format(used=self._tokens, limit=self._max_tokens))
            )
        return notes


def _last_ai(response: Any) -> AIMessage | None:
    if isinstance(response, AIMessage):
        return response
    for message in reversed(list(getattr(response, "result", None) or [])):
        if isinstance(message, AIMessage):
            return message
    return None


class ToolGovernorMiddleware(AgentMiddleware):
    def __init__(
        self,
        *,
        concurrency: int,
        threshold: int = CIRCUIT_THRESHOLD,
        redact: Callable[[str], str] | None = None,
    ) -> None:
        super().__init__()
        self._sem = asyncio.Semaphore(max(1, concurrency))
        self._threshold = threshold
        self._redact = redact
        self._failures: dict[str, int] = {}

    def failures_of(self, name: str) -> int:
        return self._failures.get(name, 0)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call or {}
        name = str(call.get("name", ""))

        if self._failures.get(name, 0) >= self._threshold:
            return ToolMessage(
                content=CIRCUIT_OPEN_RESULT.format(n=self._threshold),
                tool_call_id=str(call.get("id", "")),
                name=name,
                status="error",
            )

        async with self._sem:
            try:
                result = await handler(request)
            except LimitExceeded as exc:
                result = ToolMessage(
                    content=f"委派已中止：{exc.message}",
                    tool_call_id=str(call.get("id", "")),
                    name=name,
                    status="error",
                )

        if _is_failure(result):
            self._failures[name] = self._failures.get(name, 0) + 1
            if self._failures[name] == self._threshold:
                logger.warning("工具 %s 连续失败 %d 次，已熔断", name, self._threshold)
        else:
            self._failures.pop(name, None)

        if self._redact is not None and isinstance(result, ToolMessage):
            result = _redacted(result, self._redact)
        return result


def _redacted(message: ToolMessage, redact: Callable[[str], str]) -> ToolMessage:
    content = message.content
    if isinstance(content, str):
        masked: Any = redact(content)
    else:
        masked = [
            {**block, "text": redact(block["text"])}
            if isinstance(block, dict) and isinstance(block.get("text"), str)
            else (redact(block) if isinstance(block, str) else block)
            for block in content
        ]
    if masked == content:
        return message
    return message.model_copy(update={"content": masked})


def _is_failure(result: ToolMessage | Command[Any]) -> bool:
    return isinstance(result, ToolMessage) and getattr(result, "status", None) == "error"
