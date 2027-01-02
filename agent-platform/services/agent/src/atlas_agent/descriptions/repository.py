from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_tenancy import TenantScope
from sqlalchemy import ColumnElement, and_, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DescriptionKind, DescriptionQuestion, DescriptionSubject, DescriptionTest
from .material import Material

__all__ = ["DescriptionRepository", "Group"]

LEASE = timedelta(minutes=10)


@dataclass(frozen=True)
class Group:
    family: Literal["skill", "service"]
    name: str

    @property
    def kinds(self) -> tuple[DescriptionKind, ...]:
        return ("skill",) if self.family == "skill" else ("tool", "service")

    @classmethod
    def of(cls, kind: DescriptionKind, name: str) -> Group:
        return cls("skill" if kind == "skill" else "service", name)


class DescriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def subject(self, subject: UUID) -> DescriptionSubject | None:
        return await self._session.scalar(
            select(DescriptionSubject).where(DescriptionSubject.subject_uuid == subject)
        )

    async def subjects(self, group: Group) -> dict[str, DescriptionSubject]:
        rows = await self._session.scalars(
            select(DescriptionSubject)
            .where(DescriptionSubject.grp == group.name, DescriptionSubject.kind.in_(group.kinds))
            .order_by(DescriptionSubject.id)
        )
        return {f"{row.kind}:{row.target}": row for row in rows}

    async def register(
        self, group: Group, materials: Sequence[Material]
    ) -> dict[str, DescriptionSubject]:
        known = await self.subjects(group)
        rows = [
            {
                "subject_uuid": uuid7(),
                "tenant_uuid": TenantScope.require(),
                "kind": one.kind,
                "target": one.target,
                "grp": group.name,
            }
            for one in materials
            if key_of(one) not in known
        ]
        if rows:
            await self._session.execute(
                insert(DescriptionSubject)
                .values(rows)
                .on_conflict_do_nothing(constraint="uk_description_subject_target")
            )
            known = await self.subjects(group)
        now = {key_of(one): one.digest for one in materials}
        for key, subject in known.items():
            subject.current_hash = now.get(key)
        return known

    async def questions(
        self, subjects: Collection[UUID]
    ) -> Mapping[UUID, list[DescriptionQuestion]]:
        out: dict[UUID, list[DescriptionQuestion]] = defaultdict(list)
        if subjects:
            rows = await self._session.scalars(
                select(DescriptionQuestion)
                .where(DescriptionQuestion.subject_uuid.in_(subjects))
                .order_by(DescriptionQuestion.id)
            )
            for row in rows:
                out[row.subject_uuid].append(row)
        return out

    def add(self, rows: Iterable[Any]) -> None:
        self._session.add_all(rows)

    async def tests_of(self, subjects: Collection[UUID]) -> Sequence[DescriptionTest]:
        if not subjects:
            return []
        rows = await self._session.scalars(
            select(DescriptionTest)
            .where(DescriptionTest.subject_uuid.in_(subjects))
            .order_by(DescriptionTest.id)
        )
        return rows.all()

    async def current(
        self, subjects: Collection[DescriptionSubject]
    ) -> dict[UUID, DescriptionTest]:
        wanted = {s.subject_uuid: s.current_hash for s in subjects if s.current_hash}
        if not wanted:
            return {}
        rows = await self._session.scalars(
            select(DescriptionTest).where(
                DescriptionTest.subject_uuid.in_(wanted),
                DescriptionTest.description_hash.in_(set(wanted.values())),
            )
        )
        return {r.subject_uuid: r for r in rows if r.description_hash == wanted[r.subject_uuid]}

    async def suggested(self) -> list[tuple[DescriptionSubject, DescriptionTest]]:
        rows = await self._session.execute(
            select(DescriptionSubject, DescriptionTest)
            .join(
                DescriptionTest,
                and_(
                    DescriptionTest.subject_uuid == DescriptionSubject.subject_uuid,
                    DescriptionTest.description_hash == DescriptionSubject.current_hash,
                ),
            )
            .where(DescriptionTest.state == "done", DescriptionTest.suggestion_state == "ready")
            .order_by(DescriptionSubject.id)
        )
        return [(subject, test) for subject, test in rows]

    async def enqueue(self, tests: Sequence[Mapping[str, Any]]) -> None:
        if tests:
            tenant = TenantScope.require()
            rows = [{"test_uuid": uuid7(), "tenant_uuid": tenant, **test} for test in tests]
            await self._session.execute(
                insert(DescriptionTest)
                .values(rows)
                .on_conflict_do_nothing(constraint="uk_description_test_hash")
            )

    async def claim(self, group: Group) -> Sequence[DescriptionTest]:
        subjects = [s.subject_uuid for s in (await self.subjects(group)).values()]
        if not subjects:
            return []
        taken = await self._session.execute(
            update(DescriptionTest)
            .where(DescriptionTest.subject_uuid.in_(subjects), unfinished(), unclaimed())
            .values(claimed_at=utcnow())
            .returning(DescriptionTest.test_uuid)
            .execution_options(synchronize_session=False)
        )
        return await self.locked([row.test_uuid for row in taken])

    async def locked(self, tests: Collection[UUID]) -> Sequence[DescriptionTest]:
        if not tests:
            return []
        rows = await self._session.scalars(
            select(DescriptionTest)
            .where(DescriptionTest.test_uuid.in_(tests))
            .order_by(DescriptionTest.id)
            .with_for_update()
        )
        return rows.all()

    async def drop(self, tests: Collection[UUID]) -> None:
        if tests:
            await self._session.execute(
                delete(DescriptionTest).where(DescriptionTest.test_uuid.in_(tests))
            )

    async def waiting(self, most: int) -> list[tuple[UUID, Group]]:
        found = await self._session.execute(
            select(DescriptionSubject.tenant_uuid, DescriptionSubject.kind, DescriptionSubject.grp)
            .join(DescriptionTest, DescriptionTest.subject_uuid == DescriptionSubject.subject_uuid)
            .where(unfinished(), unclaimed())
            .order_by(DescriptionTest.updated_at)
            .limit(most)
        )
        return list(dict.fromkeys((tenant, Group.of(kind, grp)) for tenant, kind, grp in found))


def key_of(material: Material) -> str:
    return f"{material.kind}:{material.target}"


def unfinished() -> ColumnElement[bool]:
    return or_(
        DescriptionTest.state.in_(("queued", "running")),
        and_(DescriptionTest.state == "done", DescriptionTest.suggestion_state == "wanted"),
    )


def unclaimed() -> ColumnElement[bool]:
    return or_(DescriptionTest.claimed_at.is_(None), DescriptionTest.claimed_at < utcnow() - LEASE)
