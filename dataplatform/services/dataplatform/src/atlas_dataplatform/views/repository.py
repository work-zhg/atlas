from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow, uuid7
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from .model import ClosedTenant, RegistrationState, ViewRegistration

__all__ = ["ClosedTenants", "Pending", "RegistrationRepository"]

INSERT_PAGE = 1000


@dataclass(frozen=True)
class Pending:
    tenant_uuid: UUID
    views: tuple[str, ...]


class RegistrationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_missing(self, wanted: Sequence[tuple[UUID, str]], now: datetime) -> None:
        have = {
            (tenant, view)
            for tenant, view in await self.session.execute(
                select(ViewRegistration.tenant_uuid, ViewRegistration.view_name).where(
                    ViewRegistration.tenant_uuid.in_({tenant for tenant, _ in wanted})
                )
            )
        }
        rows = [
            {
                "registration_uuid": uuid7(),
                "tenant_uuid": tenant,
                "view_name": view,
                "state": RegistrationState.WAITING.value,
                "failures": 0,
                "next_try_at": now,
                "created_at": now,
                "updated_at": now,
            }
            for tenant, view in wanted
            if (tenant, view) not in have
        ]
        # 逐个：一页 INSERT_PAGE 行，只有第一次发布或加了新视图时才有
        for start in range(0, len(rows), INSERT_PAGE):
            await self.session.execute(
                insert(ViewRegistration)
                .values(rows[start : start + INSERT_PAGE])
                .on_conflict_do_nothing(
                    index_elements=[ViewRegistration.tenant_uuid, ViewRegistration.view_name]
                )
            )

    async def claim(
        self, limit: int, now: datetime, lease: timedelta, *, tenant_uuid: UUID | None = None
    ) -> list[Pending]:
        due = (
            select(ViewRegistration.id)
            .where(
                ViewRegistration.state == RegistrationState.WAITING.value,
                ViewRegistration.next_try_at <= now,
            )
            .order_by(ViewRegistration.next_try_at, ViewRegistration.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        if tenant_uuid is not None:
            due = due.where(ViewRegistration.tenant_uuid == tenant_uuid)
        ids = [*await self.session.scalars(due)]
        if not ids:
            return []
        rows = await self.session.execute(
            update(ViewRegistration)
            .where(ViewRegistration.id.in_(ids))
            .values(next_try_at=now + lease, updated_at=now)
            .returning(ViewRegistration.tenant_uuid, ViewRegistration.view_name)
        )
        mine: dict[UUID, list[str]] = {}
        for tenant, view in rows:
            mine.setdefault(tenant, []).append(view)
        return [Pending(tenant, tuple(sorted(views))) for tenant, views in mine.items()]

    async def done(self, pending: Pending, now: datetime) -> None:
        await self._settle(
            pending,
            {
                "state": RegistrationState.DONE.value,
                "failures": 0,
                "error": None,
                "registered_at": now,
                "updated_at": now,
            },
        )

    async def failed(self, pending: Pending, why: str, now: datetime) -> None:
        await self._settle(
            pending,
            {"failures": ViewRegistration.failures + 1, "error": why[:500], "updated_at": now},
        )

    async def _settle(self, pending: Pending, values: dict[str, object]) -> None:
        await self.session.execute(
            update(ViewRegistration)
            .where(
                ViewRegistration.tenant_uuid == pending.tenant_uuid,
                ViewRegistration.view_name.in_(pending.views),
                ViewRegistration.state == RegistrationState.WAITING.value,
            )
            .values(**values)
        )


class ClosedTenants:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        async with self._sessions() as s, s.begin():
            await s.execute(
                insert(ClosedTenant)
                .values(
                    tenant_uuid=tenant_uuid,
                    closed_at=now,
                    purge_cursor="",
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=[ClosedTenant.tenant_uuid])
            )

    async def all(self) -> list[UUID]:
        async with self._sessions() as s:
            return [*await s.scalars(select(ClosedTenant.tenant_uuid).order_by(ClosedTenant.id))]

    async def get(self, tenant_uuid: UUID) -> ClosedTenant | None:
        async with self._sessions() as s:
            return await s.scalar(
                select(ClosedTenant).where(ClosedTenant.tenant_uuid == tenant_uuid)
            )

    async def progressed(self, tenant_uuid: UUID, cursor: str, *, done: bool) -> None:
        now = utcnow()
        values: dict[str, object] = {"purge_cursor": "" if done else cursor, "updated_at": now}
        if done:
            values["purged_at"] = now
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(ClosedTenant).where(ClosedTenant.tenant_uuid == tenant_uuid).values(**values)
            )

    async def to_sweep(self, purged_before: datetime, limit: int) -> list[UUID]:
        async with self._sessions() as s:
            return [
                *await s.scalars(
                    select(ClosedTenant.tenant_uuid)
                    .where(ClosedTenant.purged_at < purged_before, ClosedTenant.swept_at.is_(None))
                    .order_by(ClosedTenant.id)
                    .limit(limit)
                )
            ]

    async def swept(self, tenant_uuid: UUID) -> None:
        now = utcnow()
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(ClosedTenant)
                .where(ClosedTenant.tenant_uuid == tenant_uuid)
                .values(swept_at=now, updated_at=now)
            )
