from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from atlas_engine.contracts.capability import STAGE_SELECT, CapabilityPool, SelectionResult
from atlas_engine.kernel.middleware._utils import append_to_system_message
from atlas_engine.kernel.stages import stage

__all__ = ["TOOL_SEARCH", "CapabilityMiddleware"]

TOOL_SEARCH = "tool_search"

_DESCRIPTION = (
    "从系统提示词里列出的、还没加载的技能和工具中，找出办这件事要用的并加载。"
    "加载以后当场就能用。手上的技能和工具办不了这件事时才用它；"
    "没有找到就如实告诉用户，不要拿不相干的凑数。"
)


class _Args(BaseModel):
    need: str = Field(
        description=(
            "用一句话写明要办的事，例如「销售额低于 10 万时通知我」；"
            "已经知道名称就写 `select:名称`，几个名称用逗号隔开。"
        )
    )


class CapabilityMiddleware(AgentMiddleware):
    def __init__(self, pool: CapabilityPool) -> None:
        super().__init__()
        self._pool = pool
        self.tools: list[BaseTool] = [self._search_tool()] if pool.size else []

    def _search_tool(self) -> BaseTool:
        async def search(need: str) -> str:
            return (await self._staged(self._pool.search(need))).text

        return StructuredTool.from_function(
            name=TOOL_SEARCH,
            description=_DESCRIPTION,
            coroutine=search,
            args_schema=_Args,
        )

    async def _staged(self, work: Awaitable[SelectionResult]) -> SelectionResult:
        with stage(STAGE_SELECT, total=self._pool.size) as done:
            found = await work
            done.update(found.event)
        return found

    async def awrap_model_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        tools = [t for t in request.tools if not self._pool.hidden(str(getattr(t, "name", "")))]
        system = request.system_message
        if text := self._pool.prompt():
            system = append_to_system_message(system, text)
        return await handler(request.override(tools=tools, system_message=system))

    async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        name = str(request.tool_call["name"])
        if not self._pool.hidden(name):
            self._pool.touch(name)
            return await handler(request)
        found = await self._staged(self._pool.claim(name))
        return ToolMessage(
            content=found.text,
            name=name,
            tool_call_id=request.tool_call["id"],
            status="error",
        )
