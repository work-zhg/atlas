from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import DigitalEmployee, Team

__all__ = ["TeamRepository"]


class TeamRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: Team | DigitalEmployee) -> None:
        self._session.add(row)

    async def get(self, team_uuid: UUID) -> Team | None:
        return await self._session.scalar(select(Team).where(Team.uuid == team_uuid))

    async def by_name(self, name: str, *, exclude: UUID | None = None) -> UUID | None:
        stmt = select(Team.uuid).where(Team.name == name)
        if exclude:
            stmt = stmt.where(Team.uuid != exclude)
        return await self._session.scalar(stmt)

    async def page(
        self,
        *,
        only: Collection[UUID] | None,
        include_archived: bool,
        q: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Team], int]:
        stmt = select(Team)
        if only is not None:
            stmt = stmt.where(Team.uuid.in_(only))
        if not include_archived:
            stmt = stmt.where(Team.status == "active")
        if q and q.strip():
            stmt = stmt.where(Team.name.icontains(q.strip(), autoescape=True))
        total = await self._session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self._session.scalars(stmt.order_by(Team.id).limit(limit).offset(offset))
        return list(rows), int(total or 0)

    async def named(self, name: str) -> Team | None:
        return await self._session.scalar(select(Team).where(Team.name == name))

    async def get_many(self, team_uuids: Collection[UUID]) -> dict[UUID, Team]:
        if not team_uuids:
            return {}
        rows = await self._session.scalars(select(Team).where(Team.uuid.in_(team_uuids)))
        return {row.uuid: row for row in rows}

    async def agents(
        self, team_uuid: UUID, uuids: Collection[UUID] | None = None
    ) -> list[DigitalEmployee]:
        stmt = (
            select(DigitalEmployee)
            .where(DigitalEmployee.team_uuid == team_uuid)
            .order_by(DigitalEmployee.id)
        )
        if uuids is not None:
            stmt = stmt.where(DigitalEmployee.uuid.in_(uuids))
        return list(await self._session.scalars(stmt))

    async def tenants_with_agents(self) -> list[UUID]:
        return list(await self._session.scalars(select(DigitalEmployee.tenant_uuid).distinct()))

    async def every_agent(self) -> list[DigitalEmployee]:
        return list(
            await self._session.scalars(select(DigitalEmployee).order_by(DigitalEmployee.id))
        )

    async def agent_by_atlas_id(
        self, team_uuid: UUID, atlas_agent_id: str
    ) -> DigitalEmployee | None:
        return await self._session.scalar(
            select(DigitalEmployee).where(
                DigitalEmployee.team_uuid == team_uuid,
                DigitalEmployee.atlas_agent_id == atlas_agent_id,
            )
        )

    async def remove_agent(self, agent: DigitalEmployee) -> None:
        await self._session.delete(agent)
