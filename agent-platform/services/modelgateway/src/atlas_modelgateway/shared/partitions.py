"""调用记录分区维护：模型网关（启动与每日建下月分区）与管理平台（CallRetentionJob）共用。

★ 运行账号不能建表、删表：建分区、删分区由迁移时建好的数据库函数来做（m0008）。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["PartitionKeeper"]


class PartitionKeeper:
    """调用记录按月分区：本月和下个月的分区提前建好（启动时、每天各一次）。"""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sm = sessionmaker

    async def ensure(self, now: datetime | None = None) -> None:
        month = (now or datetime.now(UTC)).astimezone(UTC).date()
        async with self._sm() as session:
            await session.execute(text("SELECT gw_call_partitions_ensure(:m, 2)"), {"m": month})
            await session.commit()

    async def drop_before(self, cutoff: datetime) -> list[str]:
        """保留期之外的分区整块删掉。返回删了哪些。"""
        async with self._sm() as session:
            dropped = await session.scalars(
                text("SELECT * FROM gw_call_partitions_drop(:m)"),
                {"m": cutoff.astimezone(UTC).date()},
            )
            names = list(dropped)
            await session.commit()
        return names
