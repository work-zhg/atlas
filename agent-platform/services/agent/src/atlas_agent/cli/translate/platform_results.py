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
        if call_id:
            self._kept = [k for k in self._kept if k.call_id != call_id]
        self._kept.append(_Kept(call_id or None, tool, args, artifact))

    def take(self, tool_call_id: str, title: str, args: Any) -> dict[str, Any] | None:
        for i, kept in enumerate(self._kept):
            if tool_call_id and kept.call_id == tool_call_id:
                return self._kept.pop(i).artifact
        for i, kept in enumerate(self._kept):
            if title and title.endswith(kept.tool) and args == kept.args:
                return self._kept.pop(i).artifact
        return None

    def unclaimed(self) -> list[str]:
        return [k.call_id or k.tool for k in self._kept]
