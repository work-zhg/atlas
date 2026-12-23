"""删企业时清掉它的授权和岗位。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Grant, Position, PositionRole
from ..kernel.purge import purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(
        session,
        (
            Grant,
            PositionRole,
            Position,
        ),
        tenant_uuid,
    )
