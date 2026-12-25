from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, NotRequired

from langchain.agents.middleware.types import (
    AgentMiddleware,
    AgentState,
    OmitFromOutput,
    hook_config,
)
from langchain_core.messages import AIMessage, AnyMessage, RemoveMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import Command

from atlas_engine.contracts.suspension import WaitingOn, merge_waits

__all__ = ["SuspensionMiddleware", "SuspensionState", "release_wait"]


class SuspensionState(AgentState):
    waiting_on: NotRequired[Annotated[WaitingOn, merge_waits]]
    decisions: NotRequired[Annotated[dict[str, Any], OmitFromOutput]]
    run_id: NotRequired[Annotated[str, OmitFromOutput]]


class SuspensionMiddleware(AgentMiddleware):
    state_schema = SuspensionState

    def before_agent(self, state: Any, runtime: Any = None) -> dict[str, Any] | None:  # noqa: ARG002
        messages = state["messages"]
        if not messages:
            return None

        answered_ids = {msg.tool_call_id for msg in messages if msg.type == "tool"}
        skip = answered_ids | set(state.get("waiting_on") or {})

        if not any(
            tool_call["id"] is not None and tool_call["id"] not in skip
            for msg in messages
            if isinstance(msg, AIMessage)
            for tool_call in (*msg.tool_calls, *msg.invalid_tool_calls)
        ):
            return None

        patched_messages: list[AnyMessage] = []
        for msg in messages:
            patched_messages.append(msg)
            if not isinstance(msg, AIMessage):
                continue
            for tool_call in (*msg.tool_calls, *msg.invalid_tool_calls):
                tool_call_id = tool_call["id"]
                if tool_call_id is None or tool_call_id in skip:
                    continue
                name = tool_call["name"] or "unknown"
                if tool_call.get("type") == "invalid_tool_call":
                    content = f"Tool call {name} with id {tool_call_id} could not be executed - arguments were malformed or truncated."
                else:
                    content = f"Tool call {name} with id {tool_call_id} was cancelled - another message came in before it could be completed."
                patched_messages.append(ToolMessage(content=content, name=name, tool_call_id=tool_call_id))

        return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *patched_messages]}

    @hook_config(can_jump_to=["tools", "end"])
    def before_model(self, state: Any, runtime: Any = None) -> dict[str, Any] | None:
        waits = state.get("waiting_on") or {}
        if not waits:
            return None

        decisions = state.get("decisions") or {}
        if any((wait or {}).get("token") in decisions for wait in waits.values()):
            return {"jump_to": "tools"}

        return {"jump_to": "end"}

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        done = _completed_result(request)
        if done is not None:
            return done
        if (call_id := _replay_of(request)) is not None:
            return release_wait(handler(request), call_id)
        return handler(request)

    async def awrap_tool_call(
        self, request: Any, handler: Callable[[Any], Awaitable[Any]]
    ) -> Any:
        done = _completed_result(request)
        if done is not None:
            return done
        if (call_id := _replay_of(request)) is not None:
            return release_wait(await handler(request), call_id)
        return await handler(request)


def release_wait(result: ToolMessage | Command[Any], tool_call_id: str) -> Command[Any]:
    release = {tool_call_id: None}
    if not isinstance(result, Command):
        return Command(update={"messages": [result], "waiting_on": release})
    update = result.update
    if isinstance(update, dict):
        merged: Any = {**update, "waiting_on": {**release, **(update.get("waiting_on") or {})}}
    else:
        merged = [("waiting_on", release), *(update or ())]
    return Command(graph=result.graph, update=merged, resume=result.resume, goto=result.goto)


def _replay_of(request: Any) -> str | None:
    state = getattr(request, "state", None)
    waits = state.get("waiting_on") if isinstance(state, dict) else None
    call_id = (getattr(request, "tool_call", None) or {}).get("id")
    if not waits or not call_id:
        return None
    wait = waits.get(call_id) or {}
    return str(call_id) if wait.get("reason") == "replay" else None


def _completed_result(request: Any) -> ToolMessage | None:
    state = getattr(request, "state", None)
    messages = state.get("messages") if isinstance(state, dict) else None
    if not messages:
        return None
    call_id = (getattr(request, "tool_call", None) or {}).get("id")
    if not call_id:
        return None
    for message in reversed(messages):
        if not isinstance(message, ToolMessage):
            break
        if message.tool_call_id == call_id:
            return message
    return None
