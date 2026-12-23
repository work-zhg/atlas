"""主题与条目的全部入口（doc/memory-design.html §3.3–§3.6）。

★ 写操作拿到的实例都已锁住（SELECT … FOR UPDATE，AccessControl.lock）：同一个作用域实例的写入
  一次只执行一个，锁随请求的事务提交释放。用数据库行锁而不是 Redis 锁：锁和事务同生共死，多副本
  部署同样有效，没有「锁过期了事务还在写」的窗口；条目编号、版本号也就能直接在实例行上递增。
  读不加锁。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from atlas_base import utcnow

from ..db.models import Entry, MemoryInstance, Topic
from ..errors import Conflict, Invalid, NotFound
from .journal import ChangeJournal, ChangeRecord
from .latest_wins import LatestWins
from .repository import ContentRepository
from .supersession import SupersessionChain
from .values import (
    EntryFilter,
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

    # ── 主题

    async def catalog(self, inst: MemoryInstance | None) -> list[Topic]:
        return [] if inst is None else await self._repo.catalog(inst)

    async def load(self, inst: MemoryInstance | None, code: str) -> tuple[Topic, list[Entry]]:
        topic = await self._repo.require_topic(inst, code)
        return topic, (await self._repo.active_entries([topic])).get(topic.uuid, [])

    async def load_many(
        self, inst: MemoryInstance | None, codes: Iterable[str]
    ) -> list[tuple[Topic, list[Entry]]]:
        """若干主题和它们的全部有效条目，一次取完（Atlas 重建常驻块）。
        不存在、已拆分的不在结果里。"""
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
            raise Conflict(f"主题 {code} 已存在", code="TOPIC_EXISTS", topic=topic_view(existing))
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
        # ★ 描述、扩展属性变了也换版本号：客户端的常驻快照里有它们
        [change] = await self._versioning.touch(inst, [topic], recount=False)
        return topic, change

    async def delete_topic(self, inst: MemoryInstance, code: str) -> None:
        """删除空主题。有有效条目的不能删 —— 先移走或遗忘（删除条目要经修订历史，不能连带）。"""
        topic = await self._repo.require_topic(inst, code)
        if topic.entry_count:
            raise Conflict(f"主题 {code} 里还有 {topic.entry_count} 条有效条目，不能删除")
        topic.retire()
        await self._versioning.touch(inst, [topic], recount=False)

    # ── 写入（§3.5）

    async def write(self, inst: MemoryInstance, req: WriteRequest) -> WriteResult:
        """一次写入 = 删除若干旧条目 + 至多新增一条，在一个事务里完成。以客户端时间判先后
        （LatestWins）。返回结果（也原样存在修订上，供幂等重放）：

        outcome    applied | discarded
        revision   这次修订的 id（discarded / 什么都没变时为 None）
        added      新增的条目
        removed    实际删除的条目编号（沿取代关系找到的那些）
        skipped    已被更早地遗忘、因而只做新增的编号
        changed    受影响主题写入前后的版本号
        conflicts  作废时：哪些条目已有更新的信息
        """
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
            return _result("discarded", conflicts=verdict.conflicts, reason="newer")
        heads = verdict.heads
        if content is None and not heads:
            # 要遗忘的都已被更早地遗忘：什么都不用做
            return _result("applied", skipped=verdict.skipped)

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

        result = _result(
            "applied",
            revision=str(change.uuid),
            added=entry_view(added, target.code) if added and target else None,
            removed=sorted(heads),
            skipped=verdict.skipped,
            changed=[c.as_dict() for c in changes],
        )
        await self._journal.record(
            inst, replace(change, added=[added.number] if added else [], result=result)
        )
        return result

    # ── 移动（§3.3）

    async def move(
        self, inst: MemoryInstance, numbers: list[int], to_code: str
    ) -> list[TopicChange]:
        """把条目移到另一个主题。不改条目的内容、编号、时间和来源。"""
        if not numbers:
            raise Invalid("至少给出一条条目")
        target = await self._repo.require_topic(inst, to_code)
        entries = await self._repo.entries(inst, numbers)
        for e in entries:
            if e.status != "active":
                raise Conflict(f"条目 #{e.number} 已删除，不能移动", code="ENTRY_NOT_ACTIVE")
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

    # ── 拆分（§3.6）

    async def split(
        self, inst: MemoryInstance, code: str, plan: SplitPlan
    ) -> tuple[list[Topic], list[TopicChange]]:
        """按客户端给的分组拆分主题：新建子主题、移动条目、原主题标为已拆分，一个事务完成。

        ★ 只移动、不改写。
        """
        topic = await self._repo.require_topic(inst, code)
        taken = await self._repo.active_topics(inst, set(plan.codes) - {code})
        entries = (await self._repo.active_entries([topic])).get(topic.uuid, [])
        by_number = {e.number: e for e in entries}
        plan.check(topic, by_number.keys(), {t.code for t in taken})

        version_before = topic.version
        version = inst.next_version()
        topic.mark_split(plan.codes, version)
        # ★ 先让原主题让出编码（部分唯一索引只管有效主题），子主题才能沿用同一个编码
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

    # ── 浏览

    async def browse(
        self, inst: MemoryInstance | None, want: EntryFilter
    ) -> tuple[list[tuple[Entry, str]], int]:
        return ([], 0) if inst is None else await self._repo.search(inst, want)

    async def detail(self, inst: MemoryInstance | None, number: int) -> dict[str, Any]:
        """一条条目和它的演变过程（取代链上的全部条目，按编号排）。"""
        if inst is None:
            raise NotFound(f"条目 #{number} 不存在", code="ENTRY_NOT_FOUND")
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


def _result(outcome: str, **known: Any) -> WriteResult:
    return {
        "outcome": outcome,
        "revision": None,
        "added": None,
        "removed": [],
        "skipped": [],
        "changed": [],
        "conflicts": [],
        **known,
    }
