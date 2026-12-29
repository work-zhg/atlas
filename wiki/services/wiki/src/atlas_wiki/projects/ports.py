from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["HeadMoved"]


class HeadMoved(Protocol):
    async def __call__(self, session: AsyncSession, project_uuid: UUID, commit: str) -> None: ...
