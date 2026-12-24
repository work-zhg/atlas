"""删企业时清掉它的开通记录、自定义角色（角色上的操作、菜单随外键级联）。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Role, TenantApp
from ..kernel.purge import purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(
        session,
        (
            TenantApp,
            Role,
        ),
        tenant_uuid,
    )
