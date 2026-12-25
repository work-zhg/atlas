from __future__ import annotations

from typing import Any

from atlas_acp.v1 import tool_status

__all__ = ["ProgressTracker"]


class ProgressTracker:
    def __init__(self, *, idle_s: float, tool_idle_s: float) -> None:
        self._idle_s = idle_s
        self._tool_idle_s = tool_idle_s
        self.in_progress_tools: set[str] = set()

    def observe(self, raw_update: dict[str, Any]) -> None:
        status = tool_status(raw_update)
        if status is None:
            return
        if status.finished:
            self.in_progress_tools.discard(status.tool_call_id)
        else:
            self.in_progress_tools.add(status.tool_call_id)

    @property
    def idle_threshold(self) -> float:
        return self._tool_idle_s if self.in_progress_tools else self._idle_s
