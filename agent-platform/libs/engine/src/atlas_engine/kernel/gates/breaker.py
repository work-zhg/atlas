from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.kernel.gates.base import PASS, Gate, Ruling, refuse
from atlas_engine.kernel.toolbox import Toolbox
from atlas_engine.kernel.turn import Turn

__all__ = ["CIRCUIT_OPEN_RESULT", "CIRCUIT_THRESHOLD", "SERVER_OPEN_RESULT", "BreakerGate"]

logger = logging.getLogger(__name__)

CIRCUIT_THRESHOLD = 3

CIRCUIT_OPEN_RESULT = "该工具已连续失败 {n} 次，已被停用。请改用其他方式完成任务，不要再调用它。"
SERVER_OPEN_RESULT = (
    "外部服务 {server} 已经连续 {n} 次连不上，这一段里停用，这次调用没有执行。"
    "它的其他工具也一样：换别的办法，或者告诉用户这个服务现在用不了。"
)

_COUNTED = (Outcome.FAILED, Outcome.UNKNOWN)


class BreakerGate(Gate):
    def __init__(
        self,
        toolbox: Toolbox,
        *,
        threshold: int = CIRCUIT_THRESHOLD,
        redact: Callable[[str], str] | None = None,
    ) -> None:
        self._toolbox = toolbox
        self._threshold = threshold
        self._redact = redact
        self._tools: dict[str, int] = {}
        self._servers: dict[str, int] = {}

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        tool = self._toolbox.find(call.name)
        if tool is not None and self._servers.get(tool.server, 0) >= self._threshold:
            return refuse(call, SERVER_OPEN_RESULT.format(server=tool.server, n=self._threshold))
        if self._tools.get(call.name, 0) >= self._threshold:
            return refuse(call, CIRCUIT_OPEN_RESULT.format(n=self._threshold))
        return PASS

    async def dress(self, turn: Turn, call: ToolCall, result: CallResult) -> CallResult:
        if self._redact is None:
            return result
        return replace(result, content=_redacted(result.content, self._redact))

    async def settled(self, turn: Turn, results: Sequence[CallResult]) -> None:
        by_tool: dict[str, list[CallResult]] = {}
        by_server: dict[str, list[CallResult]] = {}
        for result in results:
            by_tool.setdefault(result.name, []).append(result)
            tool = self._toolbox.find(result.name)
            if tool is not None and tool.server:
                by_server.setdefault(tool.server, []).append(result)
        for name, done in by_tool.items():
            self._count(self._tools, name, done, [r.outcome in _COUNTED for r in done])
        for server, done in by_server.items():
            self._count(self._servers, server, done, [r.unreachable for r in done])

    def _count(
        self, counts: dict[str, int], key: str, results: list[CallResult], failed: list[bool]
    ) -> None:
        if any(result.outcome is Outcome.DONE for result in results):
            counts.pop(key, None)
        elif any(failed):
            counts[key] = counts.get(key, 0) + 1
            if counts[key] == self._threshold:
                logger.warning("%s 连续 %d 步失败，这一段里停用", key, self._threshold)


def _redacted(content: Any, redact: Callable[[str], str]) -> Any:
    if isinstance(content, str):
        return redact(content)
    return [
        {**block, "text": redact(block["text"])} if isinstance(block.get("text"), str) else block
        for block in content
    ]
