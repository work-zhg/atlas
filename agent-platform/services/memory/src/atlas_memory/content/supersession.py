"""沿取代关系走（§3.5）：条目现在的样子，和它所在的整条取代链。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from ..db.models import Entry, MemoryInstance
from .repository import ContentRepository, pick

__all__ = ["Forgotten", "SupersessionChain"]


@dataclass(frozen=True)
class Forgotten:
    """条目被遗忘了（删除且没有后继）。"""

    at: datetime | None


class SupersessionChain:
    def __init__(self, repo: ContentRepository) -> None:
        self._repo = repo

    async def currents(
        self, inst: MemoryInstance, numbers: Iterable[int]
    ) -> dict[int, Entry | Forgotten]:
        """编号 → 条目现在的样子：还有效就是它，被取代就是现在的有效条目，被遗忘就是那次遗忘。

        取代链一次查出来，在内存里往后走。
        """
        wanted = list(dict.fromkeys(numbers))
        if not wanted:
            return {}
        known = await self._repo.linked(inst, wanted)
        return {e.number: self.follow(e, known) for e in pick(known, wanted)}

    @staticmethod
    def follow(entry: Entry, known: Mapping[int, Entry]) -> Entry | Forgotten:
        seen: set[int] = set()
        while entry.status != "active":
            seen.add(entry.number)
            after = known.get(entry.superseded_by) if entry.superseded_by is not None else None
            if after is None or after.number in seen:
                return Forgotten(entry.retired_at)
            entry = after
        return entry

    async def component(self, inst: MemoryInstance, number: int) -> tuple[Entry, list[Entry]]:
        """(条目, 它所在的整条取代链：前驱、后继两个方向连起来的全部条目)。"""
        chain = await self._repo.linked(inst, [number], both_ways=True)
        [entry] = pick(chain, [number])
        return entry, list(chain.values())
