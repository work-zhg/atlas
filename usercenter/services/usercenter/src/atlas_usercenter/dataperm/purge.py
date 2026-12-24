"""删企业时清掉它的数据权限。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataAcl, DataObject, DataTypeAcl
from ..kernel.purge import purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(
        session,
        (
            DataAcl,
            DataTypeAcl,
            DataObject,
        ),
        tenant_uuid,
    )
