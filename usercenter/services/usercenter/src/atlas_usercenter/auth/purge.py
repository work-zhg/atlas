"""删企业时清掉它的登录记录。登录会话随人级联删除。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import LoginLog
from ..kernel.purge import purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(session, (LoginLog,), tenant_uuid)
