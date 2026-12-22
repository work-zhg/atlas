"""ConnectionRepository：读写表 rp_connection（按当前企业自动过滤）；保存时比对版本号。

★ 删除锁连接行（FOR UPDATE），建数据集读连接时加共享锁（FOR SHARE）：先查「没人用」再删的空档里
  有人建了数据集，两边会互相等，不会留下指向已删连接的数据集。
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import Connection

__all__ = ["ConnectionRepository"]


class ConnectionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, conn_uuid: UUID, *, lock: str | None = None) -> Connection | None:
        stmt = select(Connection).where(Connection.conn_uuid == conn_uuid)
        if lock == "update":
            stmt = stmt.with_for_update()
        elif lock == "share":
            stmt = stmt.with_for_update(read=True)
        return await self.session.scalar(stmt)

    async def list(self) -> list[Connection]:
        return list(await self.session.scalars(select(Connection).order_by(Connection.id)))

    async def names(self, uuids: Iterable[UUID]) -> dict[UUID, str]:
        ids = list(set(uuids))
        if not ids:
            return {}
        rows = await self.session.execute(
            select(Connection.conn_uuid, Connection.name).where(Connection.conn_uuid.in_(ids))
        )
        return {conn_uuid: name for conn_uuid, name in rows}

    async def by_name(self, name: str) -> Connection | None:
        return await self.session.scalar(select(Connection).where(Connection.name == name))

    def add(self, conn: Connection) -> None:
        self.session.add(conn)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, conn: Connection) -> None:
        await self.session.delete(conn)
        await self.session.flush()
