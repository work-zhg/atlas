"""平台工具留给界面的结果（PlatformToolResults）。

见 c4-model/agent/cli-runtime/code-cli-runtime-translate.html。平台工具（图表）的界面结果不经 CLI
回传：MCP 结果里的结构化内容可能被 CLI 交给模型，最大 256 KB 的图表配置不能进 CLI 的上下文。
所以一轮的编排处理 tool.call 时把它记在这里，内容翻译翻到同一个调用的 tool.completed 时补进
artifact —— 前端看到的和原生逐字段一致。

调用 id 取 bridge 转来的 callId：Claude Code 在 MCP 调用的 _meta 里带着 toolUseId，它和 ACP 的
toolCallId 是同一个。对不上时按工具名 + 参数对；还对不上就只发文字结果（图不出，对话不受影响），
一轮结束时记警告。一轮一个实例。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["PlatformToolResults"]


@dataclass
class _Kept:
    call_id: str | None
    tool: str
    args: Any
    artifact: dict[str, Any]


class PlatformToolResults:
    def __init__(self) -> None:
        self._kept: list[_Kept] = []

    def keep(self, call_id: str | None, tool: str, args: Any, artifact: dict[str, Any]) -> None:
        """bridge 重连后补发同一个调用时，后一次的结果顶替前一次（同一个调用只补一张图）。"""
        if call_id:
            self._kept = [k for k in self._kept if k.call_id != call_id]
        self._kept.append(_Kept(call_id or None, tool, args, artifact))

    def take(self, tool_call_id: str, title: str, args: Any) -> dict[str, Any] | None:
        """这次调用的界面结果（取走）；没有就 None。

        title 是 CLI 给的工具名（mcp__atlas__render_chart）。
        """
        for i, kept in enumerate(self._kept):
            if tool_call_id and kept.call_id == tool_call_id:
                return self._kept.pop(i).artifact
        for i, kept in enumerate(self._kept):
            if title and title.endswith(kept.tool) and args == kept.args:
                return self._kept.pop(i).artifact
        return None

    def unclaimed(self) -> list[str]:
        """还没补上去的（调用 id 或工具名）：一轮结束时还有，说明对不上。"""
        return [k.call_id or k.tool for k in self._kept]
