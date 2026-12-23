"""TeamRepository：读写团队和团队接入的数字员工（成员和级别在用户中心，不在这里）。"""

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
        """租户内叫这个名字的团队；exclude = 不算它自己（改名时）。"""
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
        """一页和总数。only：只在这些团队里找，None = 不限。"""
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

    # ───────────────────────────── 数字员工

    async def agents(
        self, team_uuid: UUID, uuids: Collection[UUID] | None = None
    ) -> list[DigitalEmployee]:
        """按接入先后；uuids：只要这几个。"""
        stmt = (
            select(DigitalEmployee)
            .where(DigitalEmployee.team_uuid == team_uuid)
            .order_by(DigitalEmployee.id)
        )
        if uuids is not None:
            stmt = stmt.where(DigitalEmployee.uuid.in_(uuids))
        return list(await self._session.scalars(stmt))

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
