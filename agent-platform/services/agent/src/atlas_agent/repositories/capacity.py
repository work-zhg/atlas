"""CapacityRepository：租户份额（tenant_capacity）、存储用量（storage_usage），和份额要数的
在跑的 run、没退役的沙箱（c4-model/agent/code-capacity.html）。

★ 数数的都按租户自动过滤；运营接口在系统范围里调，数的就是全平台。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Run, StorageUsageRow, TenantCapacityRow, UserSandboxRow

__all__ = ["CapacityRepository"]

#: 占着资源的沙箱：在建、就绪；退役中的已经在释放，不算
_COUNTED_SANDBOX = UserSandboxRow.status.in_(("creating", "ready"))


def _live_run() -> sa.ColumnElement[bool]:
    """在跑的 run = 持有有效租约的（挂起、排队、租约过期等接管的都不算）。"""
    return sa.and_(
        Run.status == "running", Run.owner.isnot(None), Run.lease_until > datetime.now(UTC)
    )


class CapacityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ───────────────────────────── 份额

    async def get(self) -> TenantCapacityRow | None:
        return (await self._session.execute(sa.select(TenantCapacityRow))).scalar_one_or_none()

    async def lock(self) -> TenantCapacityRow:
        """在调用方的事务里锁住当前租户的份额行；还没有就按默认份额建（并发建的只有一个成功）。"""
        stmt = sa.select(TenantCapacityRow).with_for_update()
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is not None:
            return row
        try:
            async with self._session.begin_nested():
                self._session.add(TenantCapacityRow(is_default=True))
        except sa.exc.IntegrityError:
            pass  # 别的请求刚建了
        return (await self._session.execute(stmt)).scalar_one()

    async def customized(self, *, limit: int, offset: int) -> tuple[list[TenantCapacityRow], int]:
        """单独定过份额的租户，最近改的在前 → (这一页, 总数)；调用方在系统范围里。"""
        own = TenantCapacityRow.is_default.is_(False)
        total = await self._session.scalar(
            sa.select(sa.func.count(TenantCapacityRow.id)).where(own)
        )
        rows = await self._session.scalars(
            sa.select(TenantCapacityRow)
            .where(own)
            .order_by(TenantCapacityRow.updated_at.desc(), TenantCapacityRow.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total or 0

    async def record_storage(self, user_uuid: UUID, used: int) -> None:
        row = (
            await self._session.execute(
                sa.select(StorageUsageRow).where(StorageUsageRow.user_uuid == user_uuid)
            )
        ).scalar_one_or_none()
        if row is None:
            try:
                async with self._session.begin_nested():
                    self._session.add(StorageUsageRow(user_uuid=user_uuid, bytes=used))
            except sa.exc.IntegrityError:
                pass
            return
        row.bytes, row.measured_at = used, datetime.now(UTC)


class UsageMeter:
    """数用量，不另存计数：在跑的 run = 持有有效租约的；沙箱 = 在建和就绪的；存储 = 最近一次现算的。

    在调用方的事务里数，和份额行的锁在同一个事务。
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def run_owner(self, run_uuid: UUID) -> UUID | None:
        return await self._session.scalar(
            sa.select(Run.created_by_uuid).where(Run.run_uuid == run_uuid)
        )

    async def running_runs(self, *, user: UUID | None = None, exclude: UUID | None = None) -> int:
        """user：只数这个人的；exclude：正要认领的那个不算。"""
        stmt = sa.select(sa.func.count(Run.id)).where(_live_run())
        if user is not None:
            stmt = stmt.where(Run.created_by_uuid == user)
        if exclude is not None:
            stmt = stmt.where(Run.run_uuid != exclude)
        return await self._session.scalar(stmt) or 0

    async def sandboxes(self) -> int:
        stmt = sa.select(sa.func.count(UserSandboxRow.id)).where(_COUNTED_SANDBOX)
        return await self._session.scalar(stmt) or 0

    async def storage_bytes(self) -> int:
        """各人最近一次现算的用量之和。"""
        return int(await self._session.scalar(sa.select(sa.func.sum(StorageUsageRow.bytes))) or 0)

    async def used_of(self, tenants: Sequence[UUID]) -> dict[UUID, tuple[int, int, int]]:
        """{租户: (在跑的 run, 沙箱, 存储字节)}，三样各一条语句。跨租户时调用方在系统范围里。"""
        if not tenants:
            return {}

        async def grouped(table: type[Any], value: Any, *where: Any) -> dict[UUID, int]:
            rows = await self._session.execute(
                sa.select(table.tenant_uuid, value)
                .where(table.tenant_uuid.in_(tenants), *where)
                .group_by(table.tenant_uuid)
            )
            return {t: int(n) for t, n in rows}

        runs = await grouped(Run, sa.func.count(Run.id), _live_run())
        sandboxes = await grouped(
            UserSandboxRow, sa.func.count(UserSandboxRow.id), _COUNTED_SANDBOX
        )
        storage = await grouped(StorageUsageRow, sa.func.sum(StorageUsageRow.bytes))
        return {t: (runs.get(t, 0), sandboxes.get(t, 0), storage.get(t, 0)) for t in tenants}
