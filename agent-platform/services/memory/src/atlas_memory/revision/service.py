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
from ..i18n import t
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
        rev = await self._log.get(inst, revision_uuid)
        UndoGuard.check_undoable(rev)
        involved = {
            e.number: e for e in await self._content.entries(inst, [*rev.added, *rev.removed])
        }
        added = [involved[n] for n in rev.added]
        removed = [involved[n] for n in rev.removed]
        if stale := UndoGuard.stale(rev, added, removed):
            raise Conflict(t("undo.changedSince"), code="UNDO_STALE", entries=stale)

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
        entry = await self._content.entry(inst, number)
        if entry.status == "active":
            raise Conflict(t("entry.active", number=number), code="ENTRY_ACTIVE")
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
        _, chain = await self._chain.component(inst, number)
        gone = {e.number for e in chain}
        topics = await self._content.topics(inst, [e.topic_uuid for e in chain])
        await self._content.delete_entries(inst, gone)
        empty = Erasure.scrub(await self._log.mentioning(inst, gone), gone)
        await self._log.delete(inst, empty)
        changes = await self._versioning.touch(inst, [t for t in topics if t.status == "active"])
        return sorted(gone), changes

    async def purge_instance(self, inst: MemoryInstance) -> None:
        await self._log.delete_all(inst)
        await self._content.purge(inst)
        await self._registry.remove(inst)
