from __future__ import annotations

from collections.abc import Awaitable

from pydantic import BaseModel, Field

from atlas_engine.contracts.calls import ToolCall
from atlas_engine.contracts.capability import STAGE_SELECT, CapabilityPool, SelectionResult
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec
from atlas_engine.kernel.emit import stage
from atlas_engine.kernel.gates.base import PASS, Gate, Ruling, refuse
from atlas_engine.kernel.turn import Turn

__all__ = ["TOOL_SEARCH", "CapabilityGate", "search_tool"]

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


def search_tool(pool: CapabilityPool) -> ToolSpec:
    async def search(need: str) -> ToolResult:
        found = await _staged(pool, pool.search(need))
        return ToolResult(found.text)

    return ToolSpec(
        name=TOOL_SEARCH,
        description=_DESCRIPTION,
        parameters=_Args,
        call=search,
        effect=ToolEffect.READ,
        on_break=OnBreak.RERUN,
        timeout_s=60,
    )


class CapabilityGate(Gate):
    def __init__(self, pool: CapabilityPool) -> None:
        self._pool = pool

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        if not self._pool.hidden(call.name):
            self._pool.touch(call.name)
            return PASS
        found = await _staged(self._pool, self._pool.claim(call.name))
        return refuse(call, found.text)


async def _staged(pool: CapabilityPool, work: Awaitable[SelectionResult]) -> SelectionResult:
    with stage(STAGE_SELECT, total=pool.size) as done:
        found = await work
        done.update(found.event)
    return found
