"""撤销、恢复、彻底删除的规则：不查库，只看给进来的条目、主题和修订。"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from ..content.values import topic_view
from ..db.models import Entry, Revision, Topic
from ..errors import Conflict, Invalid

__all__ = ["Erasure", "HomeTopic", "UndoGuard"]


class UndoGuard:
    """★ 只在这次写入的结果仍是现状时允许撤销：新条目还有效、旧条目还是被它删除的状态。
    之后又有改动（新条目被再次取代、旧条目被恢复过……）就拒绝，让用户看清现状再操作 ——
    硬撤会把后来的改动一并抹掉。"""

    @staticmethod
    def check_undoable(rev: Revision) -> None:
        if rev.kind != "write":
            raise Invalid("只能撤销写入")
        if rev.undone_by_uuid is not None:
            raise Conflict("这次写入已经撤销过了", code="ALREADY_UNDONE")

    @staticmethod
    def stale(rev: Revision, added: Iterable[Entry], removed: Iterable[Entry]) -> list[int]:
        """对不上的编号；空 = 可以撤。"""
        return [
            e.number for e in added if e.status != "active" or e.created_rev_uuid != rev.uuid
        ] + [e.number for e in removed if e.status != "deleted" or e.retired_rev_uuid != rev.uuid]


class HomeTopic:
    """恢复的条目放回哪个主题：原主题 → 提示的主题（撤销时取新条目所在的）→ 原主题拆出来的。"""

    def __init__(self, topics: list[Topic]) -> None:
        """topics：这个实例的全部主题，含已拆分、已删除的，先建的在前。"""
        self._topics = topics
        self._by_uuid = {t.uuid: t for t in topics}
        # 同一个编码先后有过几个主题时，取最新的那个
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
    """彻底删除条目之后清修订历史。"""

    @staticmethod
    def scrub(revisions: Iterable[Revision], gone: set[int]) -> list[Revision]:
        """每条修订去掉这些编号；返回只剩空壳、该整条删掉的。"""
        return [rev for rev in revisions if rev.scrub(gone)]
