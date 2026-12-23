"""修订的浏览和反向操作（§4.7、§6.5、§7）。写操作拿到的实例都已锁住。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from atlas_base import utcnow

from ..content.journal import ChangeRecord
from ..content.repository import ContentRepository
from ..content.supersession import SupersessionChain
from ..content.values import TopicChange, check_origin
from ..content.versioning import TopicVersioning
from ..db.models import Entry, MemoryInstance, Revision, Topic
from ..errors import Conflict
from ..instance.registry import InstanceRegistry
from .log import RevisionFilter, RevisionLog
from .policies import Erasure, HomeTopic, UndoGuard

__all__ = ["RevisionService"]


class RevisionService:
    def __init__(
        self, log: RevisionLog, content: ContentRepository, registry: InstanceRegistry
    ) -> None:
        self._log = log
        self._content = content
        self._registry = registry
        self._chain = SupersessionChain(content)
        self._versioning = TopicVersioning(content)

    async def history(
        self, inst: MemoryInstance | None, want: RevisionFilter
    ) -> tuple[Sequence[Revision], int]:
        return ([], 0) if inst is None else await self._log.list(inst, want)

    async def undo(
        self,
        inst: MemoryInstance,
        revision_uuid: UUID,
        *,
        source: str = "",
        origin: Mapping[str, Any] | None = None,
    ) -> tuple[Revision, list[TopicChange]]:
        """把一次写入反向执行：删除新条目、恢复被它删除的旧条目。"""
        rev = await self._log.get(inst, revision_uuid)
        UndoGuard.check_undoable(rev)
        involved = {
            e.number: e for e in await self._content.entries(inst, [*rev.added, *rev.removed])
        }
        added = [involved[n] for n in rev.added]
        removed = [involved[n] for n in rev.removed]
        if stale := UndoGuard.stale(rev, added, removed):
            raise Conflict(
                "这次写入之后又有新的改动，不能直接撤销", code="UNDO_STALE", entries=stale
            )

        change = ChangeRecord(
            kind="undo",
            topic_code=rev.topic_code,
            removed=[e.number for e in added],
            added=[e.number for e in removed],
            occurred_at=utcnow(),
            source=source or None,
            origin=check_origin(origin),
            undoes=rev.uuid,
        )
        hint = added[0].topic_uuid if added else None
        touched = await self._content.topics(inst, [e.topic_uuid for e in added])
        for e in added:
            e.retire(change.uuid, change.occurred_at, None)
        if removed:
            homes = HomeTopic(await self._content.all_topics(inst))
            for e, home in [(e, homes.pick(e, hint)) for e in removed]:
                e.revive(home)
                touched.append(home)
        rev.mark_undone(change.uuid)
        undo = await self._log.add(inst, change)
        changes = await self._versioning.touch(inst, touched)
        return undo, changes

    async def restore(
        self,
        inst: MemoryInstance,
        number: int,
        *,
        topic: str | None = None,
        source: str = "",
        origin: Mapping[str, Any] | None = None,
    ) -> tuple[Entry, Topic, list[TopicChange]]:
        """把已删除的条目恢复为有效。原主题已拆分 / 删除时放进拆出来的主题，或调用方指定的主题。"""
        entry = await self._content.entry(inst, number)
        if entry.status == "active":
            raise Conflict(f"条目 #{number} 已是有效状态", code="ENTRY_ACTIVE")
        if topic:
            home = await self._content.require_topic(inst, topic)
        else:
            home = HomeTopic(await self._content.all_topics(inst)).pick(entry, None)
        entry.revive(home)
        await self._log.record(
            inst,
            ChangeRecord(
                kind="restore",
                topic_code=home.code,
                added=[number],
                occurred_at=utcnow(),
                source=source or None,
                origin=check_origin(origin),
            ),
        )
        return entry, home, await self._versioning.touch(inst, [home])

    async def purge_entry(
        self, inst: MemoryInstance, number: int
    ) -> tuple[list[int], list[TopicChange]]:
        """彻底删除一条条目，连同它所在的整条取代链和修订历史里的记录，不可恢复。

        ★ 整条链一起删：否则用户删掉「改用 bun」之后，旧的「用 pnpm」还留在库里。
        """
        _, chain = await self._chain.component(inst, number)
        gone = {e.number for e in chain}
        topics = await self._content.topics(inst, [e.topic_uuid for e in chain])
        await self._content.delete_entries(inst, gone)
        empty = Erasure.scrub(await self._log.mentioning(inst, gone), gone)
        await self._log.delete(inst, empty)
        changes = await self._versioning.touch(inst, [t for t in topics if t.status == "active"])
        return sorted(gone), changes

    async def purge_instance(self, inst: MemoryInstance) -> None:
        """彻底删除整个实例：修订历史、条目、主题，最后是实例行。用户中心的授权由访问控制先清。"""
        await self._log.delete_all(inst)
        await self._content.purge(inst)
        await self._registry.remove(inst)
