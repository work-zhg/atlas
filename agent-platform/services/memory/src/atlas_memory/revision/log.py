"""读写 mem_revision，并替主题与条目实现修订日志（ChangeJournal）。"""

from __future__ import annotations

import builtins
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..content.journal import ChangeRecord
from ..content.values import WriteResult, require_aware
from ..db.models import MemoryInstance, Revision
from ..db.queries import json_contains
from ..errors import Conflict, NotFound

__all__ = ["RevisionFilter", "RevisionLog", "revision_view"]


@dataclass(frozen=True)
class RevisionFilter:
    kind: str | None = None
    source: str | None = None
    #: 出处，按包含关系匹配
    origin: Mapping[str, Any] | None = None
    since: datetime | None = None
    limit: int = 100
    offset: int = 0


class RevisionLog:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, inst: MemoryInstance, change: ChangeRecord) -> None:
        await self.add(inst, change)

    async def add(self, inst: MemoryInstance, change: ChangeRecord) -> Revision:
        rev = Revision(
            uuid=change.uuid,
            instance_uuid=inst.uuid,
            kind=change.kind,
            topic_code=change.topic_code,
            removed=change.removed,
            added=change.added,
            occurred_at=change.occurred_at,
            source=change.source,
            origin=change.origin,
            detail=change.detail,
            result=change.result,
            undoes_uuid=change.undoes,
            idempotency_key=change.idempotency_key,
        )
        self._session.add(rev)
        await self._session.flush()
        return rev

    async def replay(self, inst: MemoryInstance, idempotency_key: str) -> WriteResult | None:
        rev = await self._session.scalar(
            select(Revision).where(
                Revision.instance_uuid == inst.uuid, Revision.idempotency_key == idempotency_key
            )
        )
        if rev is None:
            return None
        if rev.result is None:
            raise Conflict("这个幂等键对应的写入已被彻底删除", code="IDEMPOTENCY_GONE")
        return {**cast(WriteResult, rev.result), "replayed": True}

    async def get(self, inst: MemoryInstance, revision_uuid: UUID) -> Revision:
        rev = await self._session.scalar(
            select(Revision).where(
                Revision.instance_uuid == inst.uuid, Revision.uuid == revision_uuid
            )
        )
        if rev is None:
            raise NotFound("修订不存在", code="REVISION_NOT_FOUND")
        return rev

    async def list(
        self, inst: MemoryInstance, want: RevisionFilter
    ) -> tuple[Sequence[Revision], int]:
        """新的在前；第二项是符合条件的总数。"""
        stmt = select(Revision).where(Revision.instance_uuid == inst.uuid)
        if want.kind:
            stmt = stmt.where(Revision.kind == want.kind)
        if want.source:
            stmt = stmt.where(Revision.source == want.source)
        if want.origin:
            stmt = stmt.where(json_contains(Revision.origin, want.origin))
        if want.since is not None:
            stmt = stmt.where(Revision.created_at >= require_aware(want.since, "since"))
        total = int(
            await self._session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        rows = await self._session.scalars(
            stmt.order_by(Revision.id.desc()).offset(want.offset).limit(want.limit)
        )
        return [*rows.all()], total

    async def mentioning(
        self, inst: MemoryInstance, numbers: Collection[int]
    ) -> builtins.list[Revision]:
        """提到这些编号的修订。修订历史随每次写入增长，不整个读出来。"""
        mentions = [
            condition
            for n in numbers
            for condition in (
                json_contains(Revision.removed, [n]),
                json_contains(Revision.added, [n]),
                json_contains(Revision.detail, {"entries": [n]}),
                json_contains(Revision.detail, {"groups": [{"entries": [n]}]}),
            )
        ]
        rows = await self._session.scalars(
            select(Revision).where(Revision.instance_uuid == inst.uuid, sa.or_(*mentions))
        )
        return [*rows.all()]

    async def delete(self, inst: MemoryInstance, revisions: Collection[Revision]) -> None:
        if revisions:
            await self._session.execute(
                sa.delete(Revision).where(
                    Revision.instance_uuid == inst.uuid,
                    Revision.uuid.in_([r.uuid for r in revisions]),
                )
            )

    async def delete_all(self, inst: MemoryInstance) -> None:
        await self._session.execute(sa.delete(Revision).where(Revision.instance_uuid == inst.uuid))


class RevisionOut(TypedDict):
    id: str
    kind: str
    topic: str | None
    removed: list[int]
    added: list[int]
    occurred_at: str
    source: str | None
    origin: dict[str, Any] | None
    detail: dict[str, Any] | None
    undoes: str | None
    undone_by: str | None
    created_at: str


def revision_view(r: Revision) -> RevisionOut:
    return {
        "id": str(r.uuid),
        "kind": r.kind,
        "topic": r.topic_code,
        "removed": list(r.removed or []),
        "added": list(r.added or []),
        "occurred_at": r.occurred_at.isoformat(),
        "source": r.source,
        "origin": r.origin,
        "detail": r.detail,
        "undoes": str(r.undoes_uuid) if r.undoes_uuid else None,
        "undone_by": str(r.undone_by_uuid) if r.undone_by_uuid else None,
        "created_at": r.created_at.isoformat(),
    }
