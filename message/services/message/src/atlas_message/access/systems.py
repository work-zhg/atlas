from __future__ import annotations

from collections.abc import Sequence

from ..settings import SystemEntry

__all__ = ["SystemRegistry"]


class SystemRegistry:
    def __init__(self, entries: Sequence[SystemEntry]) -> None:
        self._entries = {e.code: e for e in entries}
        if len(self._entries) != len(entries):
            raise ValueError("systems 里有重复的编码")

    def find(self, code: str) -> SystemEntry | None:
        return self._entries.get(code)

    def entries(self) -> list[SystemEntry]:
        return list(self._entries.values())

    def receives(self, code: str) -> bool:
        entry = self._entries.get(code)
        return entry is None or entry.receive_url is not None

    def name(self, code: str) -> str:
        entry = self._entries.get(code)
        return entry.title if entry is not None else code
