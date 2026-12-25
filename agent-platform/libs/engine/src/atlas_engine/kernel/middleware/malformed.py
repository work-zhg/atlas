from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, InvalidToolCall, ToolCall, ToolMessage

from atlas_engine.kernel.context.recovery import is_output_truncated

__all__ = ["MALFORMED_RESULT", "MalformedCallMiddleware"]

logger = logging.getLogger(__name__)

MALFORMED_RESULT = (
    "参数不是合法的 JSON（{why}），这次调用没有执行。请重新调用，写出完整、合法的参数；内容很长就分几次写。"
)


class MalformedCallMiddleware(AgentMiddleware):
    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        sent = [_without_repaired(message) for message in request.messages]
        response = await handler(request.override(messages=sent))
        return replace(response, result=[_answerable(message) for message in response.result])

    async def awrap_tool_call(
        self, request: Any, handler: Callable[[Any], Awaitable[Any]]
    ) -> Any:
        call = request.tool_call
        malformed = _malformed_in(request.state.get("messages") or [], call["id"])
        if malformed is None:
            return await handler(request)
        why = _why(malformed["args"])
        logger.warning("模型给工具 %s 的参数不是合法的 JSON：%s", call["name"], why)
        return ToolMessage(
            content=MALFORMED_RESULT.format(why=why),
            name=call["name"],
            tool_call_id=call["id"],
            status="error",
        )


def _answerable(message: BaseMessage) -> BaseMessage:
    if not isinstance(message, AIMessage) or not message.invalid_tool_calls:
        return message
    if is_output_truncated(message) and not message.tool_calls:
        return message
    broken = [
        ToolCall(type="tool_call", id=call["id"], name=call["name"] or "unknown", args={})
        for call in message.invalid_tool_calls
        if call["id"]
    ]
    return message.model_copy(update={"tool_calls": [*message.tool_calls, *broken]})


def _without_repaired(message: Any) -> Any:
    if not isinstance(message, AIMessage) or not message.invalid_tool_calls:
        return message
    repaired = {call["id"] for call in message.tool_calls}
    left = [call for call in message.invalid_tool_calls if call["id"] not in repaired]
    return message.model_copy(update={"invalid_tool_calls": left})


def _malformed_in(messages: list[Any], call_id: str | None) -> InvalidToolCall | None:
    last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    if last is None:
        return None
    return next((c for c in last.invalid_tool_calls if c["id"] == call_id), None)


def _why(args: str | None) -> str:
    try:
        json.loads(args or "")
    except json.JSONDecodeError as exc:
        return f"第 {exc.pos} 个字符：{exc.msg}"
    return "要写成一个 JSON 对象"
