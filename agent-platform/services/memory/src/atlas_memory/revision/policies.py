from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from ..content.values import topic_view
from ..db.models import Entry, Revision, Topic
from ..errors import Conflict, Invalid
from ..i18n import t

__all__ = ["Erasure", "HomeTopic", "UndoGuard"]


class UndoGuard:
    @staticmethod
    def check_undoable(rev: Revision) -> None:
        if rev.kind != "write":
            raise Invalid(t("undo.onlyWrites"))
        if rev.undone_by_uuid is not None:
            raise Conflict(t("undo.already"), code="ALREADY_UNDONE")

    @staticmethod
    def stale(rev: Revision, added: Iterable[Entry], removed: Iterable[Entry]) -> list[int]:
        return [
            e.number for e in added if e.status != "active" or e.created_rev_uuid != rev.uuid
        ] + [e.number for e in removed if e.status != "deleted" or e.retired_rev_uuid != rev.uuid]


class HomeTopic:
    def __init__(self, topics: list[Topic]) -> None:
        self._topics = topics
        self._by_uuid = {x.uuid: x for x in topics}
        self._latest = {x.code: x for x in topics}

    def pick(self, entry: Entry, hint: UUID | None) -> Topic:
        for candidate in (entry.topic_uuid, hint):
            home = self._by_uuid.get(candidate) if candidate is not None else None
            if home is not None and home.status == "active":
                return home
        found = self._split_child(entry.topic_uuid)
        if found is None:
            raise Conflict(
                t("restore.topicGone"),
                code="TOPIC_REQUIRED",
                catalog=[topic_view(x) for x in self._topics if x.status == "active"],
            )
        return found

    def _split_child(self, origin: UUID) -> Topic | None:
        cur = self._by_uuid.get(origin)
        seen: set[UUID] = set()
        while cur is not None and cur.split_into and cur.uuid not in seen:
            seen.add(cur.uuid)
            children = [self._latest[code] for code in cur.split_into if code in self._latest]
            active = next((x for x in children if x.status == "active"), None)
            if active is not None:
                return active
            cur = children[0] if children else None
        return None


class Erasure:
    @staticmethod
    def scrub(revisions: Iterable[Revision], gone: set[int]) -> list[Revision]:
        return [rev for rev in revisions if rev.scrub(gone)]
