from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from ..db.models import Entry, MemoryInstance
from .repository import ContentRepository, pick

__all__ = ["Forgotten", "SupersessionChain"]


@dataclass(frozen=True)
class Forgotten:
    at: datetime | None


class SupersessionChain:
    def __init__(self, repo: ContentRepository) -> None:
        self._repo = repo

    async def currents(
        self, inst: MemoryInstance, numbers: Iterable[int]
    ) -> dict[int, Entry | Forgotten]:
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
        chain = await self._repo.linked(inst, [number], both_ways=True)
        [entry] = pick(chain, [number])
        return entry, list(chain.values())
