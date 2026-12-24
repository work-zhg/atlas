"""删企业时按 tenant_uuid 整表删：各领域的 purge.py 用它删自己的表；审计也在这里删。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AuditEvent, Base

__all__ = ["delete_rows", "purge_tables", "purge_tenant"]


async def delete_rows(session: AsyncSession, name: str, stmt: Any) -> dict[str, int]:
    """执行一条删除 → {表名: 行数}；没删到的是空字典。"""
    result = await session.execute(stmt)
    n = affected(result)
    return {name: n} if n else {}


async def purge_tables(
    session: AsyncSession, models: Iterable[type[Base]], tenant_uuid: UUID
) -> dict[str, int]:
    """按给的顺序删（子表在前）。用 Core 语句，在跨租户范围里调。"""
    out: dict[str, int] = {}
    # 逐个：一张表一条删除，表是各领域写死的几张，不随数据增长
    for model in models:
        table = model.table()
        stmt = table.delete().where(table.c.tenant_uuid == tenant_uuid)
        out |= await delete_rows(session, table.name, stmt)
    return out


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    return await purge_tables(session, (AuditEvent,), tenant_uuid)
