from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from ..db.models import Agent
from ..db.session import get_sessionmaker

__all__ = ["digital_employee_of"]


async def digital_employee_of(agent_id: UUID | str) -> UUID | None:
    async with get_sessionmaker()() as session:
        return await session.scalar(
            select(Agent.digital_employee_uid).where(Agent.agent_uuid == UUID(str(agent_id)))
        )
