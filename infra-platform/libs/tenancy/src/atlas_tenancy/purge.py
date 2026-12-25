from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapper

from .context import SystemReason, TenantScope, TenantViolation
from .model import TenantOwned

__all__ = ["PurgeReport", "TenantDataPurge"]


@dataclass
class PurgeReport:
    deleted: dict[str, int] = field(default_factory=dict)
    remaining: bool = False

    def merge(self, other: PurgeReport) -> PurgeReport:
        for k, v in other.deleted.items():
            self.deleted[k] = self.deleted.get(k, 0) + v
        self.remaining = other.remaining
        return self


def _table(model: type[TenantOwned]) -> sa.Table:
    return cast(sa.Table, cast(Mapper[Any], sa.inspect(model)).local_table)


class TenantDataPurge:
    def __init__(self, order: Sequence[type[TenantOwned]], *, base: type | None = None) -> None:
        tables = [_table(m) for m in order]
        if len({t.name for t in tables}) != len(tables):
            raise ValueError("删除顺序里有重复的表")
        if base is not None:
            owned = {
                m.local_table.name
                for m in base.registry.mappers  # type: ignore[attr-defined]
                if issubclass(m.class_, TenantOwned)
            }
            missing = owned - {t.name for t in tables}
            if missing:
                raise ValueError(f"删除顺序漏了租户表：{sorted(missing)}")
        self._tables = tables

    async def batch(
        self, session: AsyncSession, tenant_uuid: UUID, limit: int = 5000
    ) -> PurgeReport:
        if TenantScope.system_reason() is not SystemReason.OPS:
            raise TenantViolation(TenantViolation.MISSING, "删除租户数据只能在 OPS 系统范围里做")
        report = PurgeReport()
        budget = limit
        # 逐个：本服务的租户表，个数固定；按先后删，一张表一条语句
        for table in self._tables:
            if budget <= 0:
                break
            pk = next(iter(table.primary_key.columns))
            mine = table.c.tenant_uuid == tenant_uuid
            ids = sa.select(pk).where(mine).limit(budget)
            result = await session.execute(
                sa.delete(table).where(mine, pk.in_(ids.scalar_subquery()))
            )
            n = cast(sa.CursorResult[Any], result).rowcount
            if n:
                report.deleted[table.name] = n
                budget -= n
        if budget <= 0:
            report.remaining = await self._any_left(session, tenant_uuid)
        return report

    async def _any_left(self, session: AsyncSession, tenant_uuid: UUID) -> bool:
        # 逐个：本服务的租户表，个数固定；查到一张有剩就停
        for table in self._tables:
            hit = await session.scalar(
                sa.select(sa.literal(1)).where(table.c.tenant_uuid == tenant_uuid).limit(1)
            )
            if hit:
                return True
        return False
