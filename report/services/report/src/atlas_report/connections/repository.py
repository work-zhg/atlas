from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from atlas_base import load_text
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import Connection, ConnSource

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
            select(Connection.conn_uuid, Connection.name_text, Connection.name).where(
                Connection.conn_uuid.in_(ids)
            )
        )
        return {uid: load_text(saved, name) or name for uid, saved, name in rows}

    async def by_name(self, name: str) -> Connection | None:
        return await self.session.scalar(
            select(Connection).where(
                Connection.name == name, Connection.source == ConnSource.OWN.value
            )
        )

    async def by_provider(self, provider: str) -> Connection | None:
        return await self.session.scalar(
            select(Connection).where(Connection.provider == provider).with_for_update()
        )

    def add(self, conn: Connection) -> None:
        self.session.add(conn)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, conn: Connection) -> None:
        await self.session.delete(conn)
        await self.session.flush()
