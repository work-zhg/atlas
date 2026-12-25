from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from ..content.values import topic_view
from ..db.models import Entry, Revision, Topic
from ..errors import Conflict, Invalid

__all__ = ["Erasure", "HomeTopic", "UndoGuard"]


class UndoGuard:
    @staticmethod
    def check_undoable(rev: Revision) -> None:
        if rev.kind != "write":
            raise Invalid("只能撤销写入")
        if rev.undone_by_uuid is not None:
            raise Conflict("这次写入已经撤销过了", code="ALREADY_UNDONE")

    @staticmethod
    def stale(rev: Revision, added: Iterable[Entry], removed: Iterable[Entry]) -> list[int]:
        return [
            e.number for e in added if e.status != "active" or e.created_rev_uuid != rev.uuid
        ] + [e.number for e in removed if e.status != "deleted" or e.retired_rev_uuid != rev.uuid]


class HomeTopic:
    def __init__(self, topics: list[Topic]) -> None:
        self._topics = topics
        self._by_uuid = {t.uuid: t for t in topics}
        self._latest = {t.code: t for t in topics}

    def pick(self, entry: Entry, hint: UUID | None) -> Topic:
        for candidate in (entry.topic_uuid, hint):
            t = self._by_uuid.get(candidate) if candidate is not None else None
            if t is not None and t.status == "active":
                return t
        found = self._split_child(entry.topic_uuid)
        if found is None:
            raise Conflict(
                "条目原来所在的主题已不存在，请指定恢复到哪个主题",
                code="TOPIC_REQUIRED",
                catalog=[topic_view(t) for t in self._topics if t.status == "active"],
            )
        return found

    def _split_child(self, origin: UUID) -> Topic | None:
        cur = self._by_uuid.get(origin)
        seen: set[UUID] = set()
        while cur is not None and cur.split_into and cur.uuid not in seen:
            seen.add(cur.uuid)
            children = [self._latest[code] for code in cur.split_into if code in self._latest]
            active = next((t for t in children if t.status == "active"), None)
            if active is not None:
                return active
            cur = children[0] if children else None
        return None


class Erasure:
    @staticmethod
    def scrub(revisions: Iterable[Revision], gone: set[int]) -> list[Revision]:
        return [rev for rev in revisions if rev.scrub(gone)]
