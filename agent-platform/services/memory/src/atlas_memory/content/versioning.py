from __future__ import annotations

from collections.abc import Iterable

from ..db.models import MemoryInstance, Topic
from .repository import ContentRepository
from .values import TopicChange

__all__ = ["TopicVersioning"]


class TopicVersioning:
    def __init__(self, repo: ContentRepository) -> None:
        self._repo = repo

    async def touch(
        self, inst: MemoryInstance, topics: Iterable[Topic], *, recount: bool = True
    ) -> list[TopicChange]:
        unique = list({t.uuid: t for t in topics}.values())
        if not unique:
            return []
        if recount:
            await self.recount([t for t in unique if t.status == "active"])
        version = inst.next_version()
        changes = [TopicChange(t.code, t.version, version) for t in unique]
        for t in unique:
            t.version = version
        return changes

    async def recount(self, topics: list[Topic]) -> None:
        if not topics:
            return
        sizes = await self._repo.sizes(topics)
        for t in topics:
            t.entry_count, t.char_count = sizes.get(t.uuid, (0, 0))
