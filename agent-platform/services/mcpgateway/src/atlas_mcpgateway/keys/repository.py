from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ApiKey
from .owner import KeyOwner

__all__ = ["ApiKeyRepository"]


class ApiKeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, uuid: UUID) -> ApiKey | None:
        return await self._session.scalar(select(ApiKey).where(ApiKey.uuid == uuid))

    async def owned_by(self, owner: KeyOwner) -> ApiKey | None:
        if owner.key_type == "user":
            whose = [ApiKey.user_uuid == owner.user_uuid]
        else:
            whose = [
                ApiKey.client_type == owner.client_type,
                ApiKey.client_code == owner.client_code,
            ]
        return await self._session.scalar(
            select(ApiKey).where(ApiKey.key_type == owner.key_type, *whose)
        )

    async def authenticate(self, digest: str) -> ApiKey | None:
        return await self._session.scalar(
            select(ApiKey).where(
                ApiKey.secret_digest == digest,
                ApiKey.status == "active",
            )
        )

    async def page(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        mine: UUID | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[ApiKey], int]:
        where: list[ColumnElement[bool]] = [
            ApiKey.key_type == "user",
            ApiKey.secret_digest.is_not(None),
        ]
        if status:
            where.append(ApiKey.status == status)
        if needle := (q or "").strip():
            where.append(ApiKey.name.icontains(needle, autoescape=True))
        first = [case((ApiKey.user_uuid == mine, 0), else_=1)] if mine is not None else []
        rows = await self._session.scalars(
            select(ApiKey)
            .where(*where)
            .order_by(*first, ApiKey.created_at.desc(), ApiKey.id.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self._session.scalar(select(func.count(ApiKey.id)).where(*where))
        return rows.all(), int(total or 0)

    async def by_ids(self, uuids: Collection[UUID]) -> list[ApiKey]:
        if not uuids:
            return []
        return list(await self._session.scalars(select(ApiKey).where(ApiKey.uuid.in_(uuids))))

    async def clients(self, client_type: str, codes: Collection[str]) -> list[ApiKey]:
        return list(
            await self._session.scalars(
                select(ApiKey)
                .where(
                    ApiKey.key_type == "client",
                    ApiKey.client_type == client_type,
                    ApiKey.client_code.in_(codes),
                )
                .order_by(ApiKey.id)
                .with_for_update()
            )
        )

    async def find_clients(self, client_type: str, q: str, *, limit: int) -> Sequence[ApiKey]:
        where = [ApiKey.key_type == "client", ApiKey.client_type == client_type]
        if needle := q.strip():
            where.append(ApiKey.name.icontains(needle, autoescape=True))
        rows = await self._session.scalars(
            select(ApiKey).where(*where).order_by(ApiKey.name, ApiKey.id).limit(limit)
        )
        return rows.all()

    async def of_users(self, uids: Collection[UUID]) -> dict[UUID, ApiKey]:
        rows = await self._session.scalars(
            select(ApiKey).where(ApiKey.key_type == "user", ApiKey.user_uuid.in_(uids))
        )
        return {row.user_uuid: row for row in rows if row.user_uuid is not None}

    async def add(self, key: ApiKey, *, nested: bool = False) -> None:
        if nested:
            async with self._session.begin_nested():
                self._session.add(key)
                await self._session.flush()
        else:
            self._session.add(key)
            await self._session.flush()

    async def add_all(self, keys: Collection[ApiKey]) -> None:
        async with self._session.begin_nested():
            self._session.add_all(keys)
            await self._session.flush()

    async def delete(self, key: ApiKey) -> None:
        await self._session.delete(key)
        await self._session.flush()
