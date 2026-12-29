from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any, Literal, TypedDict

from atlas_base import utcnow

from ..db.models import Entry, MemoryInstance, Topic
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from .journal import ChangeJournal, ChangeRecord
from .latest_wins import LatestWins
from .repository import ContentRepository
from .supersession import SupersessionChain
from .values import (
    EntryFilter,
    EntryOut,
    SplitPlan,
    TopicChange,
    WriteRequest,
    WriteResult,
    check_attrs,
    check_origin,
    check_topic_code,
    entry_view,
    topic_view,
)
from .versioning import TopicVersioning

__all__ = ["ContentService"]


class EntryChainOut(TypedDict):
    entry: EntryOut
    chain: list[EntryOut]


class ContentService:
    def __init__(
        self,
        repo: ContentRepository,
        journal: ChangeJournal,
        *,
        entry_max_chars: int = 4_000,
        max_removes: int = 50,
    ) -> None:
        self._repo = repo
        self._journal = journal
        self._chain = SupersessionChain(repo)
        self._versioning = TopicVersioning(repo)
        self._entry_max = entry_max_chars
        self._max_removes = max_removes

    async def catalog(self, inst: MemoryInstance | None) -> list[Topic]:
        return [] if inst is None else await self._repo.catalog(inst)

    async def load(self, inst: MemoryInstance | None, code: str) -> tuple[Topic, list[Entry]]:
        topic = await self._repo.require_topic(inst, code)
        return topic, (await self._repo.active_entries([topic])).get(topic.uuid, [])

    async def load_many(
        self, inst: MemoryInstance | None, codes: Iterable[str]
    ) -> list[tuple[Topic, list[Entry]]]:
        if inst is None:
            return []
        topics = await self._repo.active_topics(inst, codes)
        entries = await self._repo.active_entries(topics)
        return [(t, entries.get(t.uuid, [])) for t in topics]

    async def create_topic(
        self,
        inst: MemoryInstance,
        code: str,
        description: str,
        attrs: Mapping[str, Any] | None,
    ) -> Topic:
        check_topic_code(code)
        if (existing := await self._repo.active_topic(inst, code)) is not None:
            raise Conflict(
                t("topic.exists", code=code), code="TOPIC_EXISTS", topic=topic_view(existing)
            )
        topic = _new_topic(inst, code, description, attrs, inst.next_version())
        await self._repo.save(topic)
        return topic

    async def update_topic(
        self,
        inst: MemoryInstance,
        code: str,
        *,
        description: str | None,
        attrs: Mapping[str, Any] | None,
    ) -> tuple[Topic, TopicChange]:
        topic = await self._repo.require_topic(inst, code)
        topic.revise(description, check_attrs(attrs) if attrs is not None else None)
        [change] = await self._versioning.touch(inst, [topic], recount=False)
        return topic, change

    async def delete_topic(self, inst: MemoryInstance, code: str) -> None:
        topic = await self._repo.require_topic(inst, code)
        if topic.entry_count:
            raise Conflict(t("topic.notEmpty", code=code, count=topic.entry_count))
        topic.retire()
        await self._versioning.touch(inst, [topic], recount=False)

    async def write(self, inst: MemoryInstance, req: WriteRequest) -> WriteResult:
        if req.idempotency_key:
            replay = await self._journal.replay(inst, req.idempotency_key)
            if replay is not None:
                return replay
        content = req.checked_content(
            entry_max_chars=self._entry_max, max_removes=self._max_removes
        )
        origin = check_origin(req.origin)
        target = (
            await self._repo.require_topic(inst, req.topic)
            if content is not None and req.topic
            else None
        )

        verdict = LatestWins.judge(req.occurred_at, await self._chain.currents(inst, req.remove))
        if verdict.conflicts:
            return {**_unchanged("discarded"), "conflicts": verdict.conflicts, "reason": "newer"}
        heads = verdict.heads
        if content is None and not heads:
            return {**_unchanged("applied"), "skipped": verdict.skipped}

        change = ChangeRecord(
            kind="write",
            topic_code=target.code if target is not None else None,
            occurred_at=req.occurred_at,
            removed=sorted(heads),
            source=req.source or None,
            origin=origin,
            idempotency_key=req.idempotency_key,
        )
        added: Entry | None = None
        if content is not None and target is not None:
            added = Entry(
                instance_uuid=inst.uuid,
                topic_uuid=target.uuid,
                number=inst.next_number(),
                content=content,
                occurred_at=req.occurred_at,
                source=req.source,
                origin=origin,
                status="active",
                created_rev_uuid=change.uuid,
            )
            self._repo.add(added)
        for head in heads.values():
            head.retire(change.uuid, req.occurred_at, added.number if added else None)

        touched = await self._repo.topics(inst, [h.topic_uuid for h in heads.values()])
        if target is not None:
            touched.append(target)
        changes = await self._versioning.touch(inst, touched)

        result: WriteResult = {
            "outcome": "applied",
            "revision": str(change.uuid),
            "added": entry_view(added, target.code) if added and target else None,
            "removed": sorted(heads),
            "skipped": verdict.skipped,
            "changed": [c.as_dict() for c in changes],
            "conflicts": [],
        }
        await self._journal.record(
            inst, replace(change, added=[added.number] if added else [], result=result)
        )
        return result

    async def move(
        self, inst: MemoryInstance, numbers: list[int], to_code: str
    ) -> list[TopicChange]:
        if not numbers:
            raise Invalid(t("entry.noneGiven"))
        target = await self._repo.require_topic(inst, to_code)
        entries = await self._repo.entries(inst, numbers)
        for e in entries:
            if e.status != "active":
                raise Conflict(t("entry.cannotMove", number=e.number), code="ENTRY_NOT_ACTIVE")
        sources = await self._repo.topics(inst, [e.topic_uuid for e in entries])
        for e in entries:
            e.move_to(target)
        changes = await self._versioning.touch(inst, [*sources, target])
        await self._journal.record(
            inst,
            ChangeRecord(
                kind="move",
                topic_code=target.code,
                occurred_at=utcnow(),
                detail={
                    "entries": [e.number for e in entries],
                    "from": sorted({t.code for t in sources if t.uuid != target.uuid}),
                    "to": target.code,
                },
            ),
        )
        return changes

    async def split(
        self, inst: MemoryInstance, code: str, plan: SplitPlan
    ) -> tuple[list[Topic], list[TopicChange]]:
        topic = await self._repo.require_topic(inst, code)
        taken = await self._repo.active_topics(inst, set(plan.codes) - {code})
        entries = (await self._repo.active_entries([topic])).get(topic.uuid, [])
        by_number = {e.number: e for e in entries}
        plan.check(topic, by_number.keys(), {t.code for t in taken})

        version_before = topic.version
        version = inst.next_version()
        topic.mark_split(plan.codes, version)
        await self._repo.flush()

        created = [_new_topic(inst, g.code, g.description, g.attrs, version) for g in plan.groups]
        await self._repo.save(*created)
        for g, child in zip(plan.groups, created, strict=True):
            for n in g.entries:
                by_number[n].move_to(child)
        await self._versioning.recount(created)
        await self._journal.record(
            inst,
            ChangeRecord(
                kind="split",
                topic_code=code,
                occurred_at=utcnow(),
                detail={
                    "from": code,
                    "groups": [{"code": g.code, "entries": g.entries} for g in plan.groups],
                },
            ),
        )
        changes = [TopicChange(code, version_before, version)]
        changes += [TopicChange(c.code, 0, version) for c in created]
        return created, changes

    async def browse(
        self, inst: MemoryInstance | None, want: EntryFilter
    ) -> tuple[list[tuple[Entry, str]], int]:
        return ([], 0) if inst is None else await self._repo.search(inst, want)

    async def detail(self, inst: MemoryInstance | None, number: int) -> EntryChainOut:
        if inst is None:
            raise NotFound(t("entry.notFound", number=number), code="ENTRY_NOT_FOUND")
        entry, chain = await self._chain.component(inst, number)
        topics = await self._repo.topics(inst, [e.topic_uuid for e in chain])
        codes = {t.uuid: t.code for t in topics}
        chain.sort(key=lambda e: e.number)
        return {
            "entry": entry_view(entry, codes.get(entry.topic_uuid)),
            "chain": [entry_view(e, codes.get(e.topic_uuid)) for e in chain],
        }


def _new_topic(
    inst: MemoryInstance,
    code: str,
    description: str,
    attrs: Mapping[str, Any] | None,
    version: int,
) -> Topic:
    return Topic(
        instance_uuid=inst.uuid,
        code=code,
        description=description.strip(),
        attrs=check_attrs(attrs),
        status="active",
        version=version,
    )


def _unchanged(outcome: Literal["applied", "discarded"]) -> WriteResult:
    return {
        "outcome": outcome,
        "revision": None,
        "added": None,
        "removed": [],
        "skipped": [],
        "changed": [],
        "conflicts": [],
    }
