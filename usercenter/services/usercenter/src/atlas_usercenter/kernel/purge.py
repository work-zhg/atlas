from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AuditEvent, Base

__all__ = ["delete_rows", "purge_tables", "purge_tenant"]


async def delete_rows(session: AsyncSession, name: str, stmt: Any) -> dict[str, int]:
    result = await session.execute(stmt)
    n = affected(result)
    return {name: n} if n else {}


async def purge_tables(
    session: AsyncSession, models: Iterable[type[Base]], tenant_uuid: UUID
) -> dict[str, int]:
    out: dict[str, int] = {}
    # 逐个：一张表一条删除，表是各领域写死的几张，不随数据增长
    for model in models:
        table = model.table()
        stmt = table.delete().where(table.c.tenant_uuid == tenant_uuid)
        out |= await delete_rows(session, table.name, stmt)
    return out


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(session, (AuditEvent,), tenant_uuid)
