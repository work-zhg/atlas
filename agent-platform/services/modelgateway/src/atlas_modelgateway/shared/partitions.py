from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["PartitionKeeper"]


class PartitionKeeper:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sm = sessionmaker

    async def ensure(self, now: datetime | None = None) -> None:
        month = (now or datetime.now(UTC)).astimezone(UTC).date()
        async with self._sm() as session:
            await session.execute(text("SELECT gw_call_partitions_ensure(:m, 2)"), {"m": month})
            await session.commit()

    async def drop_before(self, cutoff: datetime) -> list[str]:
        async with self._sm() as session:
            dropped = await session.scalars(
                text("SELECT * FROM gw_call_partitions_drop(:m)"),
                {"m": cutoff.astimezone(UTC).date()},
            )
            names = list(dropped)
            await session.commit()
        return names
