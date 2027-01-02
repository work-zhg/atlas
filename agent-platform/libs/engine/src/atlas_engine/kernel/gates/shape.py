from __future__ import annotations

import logging
from dataclasses import replace

from atlas_engine.contracts.calls import ToolCall
from atlas_engine.kernel.gates.base import PASS, Gate, Pass, Ruling, refuse
from atlas_engine.kernel.toolbox import Toolbox, checked
from atlas_engine.kernel.turn import Turn

__all__ = ["BAD_ARGUMENTS", "MALFORMED_RESULT", "NO_SUCH_TOOL", "TOOL_GONE", "ShapeGate"]

logger = logging.getLogger(__name__)

MALFORMED_RESULT = (
    "参数不是合法的 JSON（{why}），这次调用没有执行。请重新调用，写出完整、合法的参数；"
    "内容很长就分几次写。"
)
BAD_ARGUMENTS = "参数不对，这次调用没有执行：{why}。请照着这个工具的参数说明改好再调用。"
NO_SUCH_TOOL = "没有叫 {name} 的工具，这次调用没有执行。现在能用的工具：{names}。"
TOOL_GONE = (
    "工具 {name} 已经不能用了（下架了，或者没有权限），这次调用没有执行。不要再试，换别的办法。"
)


class ShapeGate(Gate):
    def __init__(self, toolbox: Toolbox) -> None:
        self._toolbox = toolbox

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        if call.broken:
            logger.warning("模型给工具 %s 的参数不是合法的 JSON：%s", call.name, call.broken)
            return refuse(call, MALFORMED_RESULT.format(why=call.broken))
        tool = self._toolbox.find(call.name)
        if tool is None:
            if call.name in {known.name for known in turn.opening.tools} | set(turn.view.tools()):
                return refuse(call, TOOL_GONE.format(name=call.name))
            names = "、".join(sorted(definition.name for definition in self._toolbox.visible()))
            return refuse(call, NO_SUCH_TOOL.format(name=call.name or "（空）", names=names))
        if self._toolbox.hidden(call.name):
            return PASS
        args, wrong = checked(tool, replace(call).args)
        if wrong:
            return refuse(call, BAD_ARGUMENTS.format(why=wrong))
        return Pass(args)
