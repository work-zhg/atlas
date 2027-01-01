from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, case, func, or_, select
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
        key_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
        client_codes: Collection[str] = (),
        mine: UUID | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[ApiKey], int]:
        where: list[ColumnElement[bool]] = []
        if key_type:
            where.append(ApiKey.key_type == key_type)
        if status:
            where.append(ApiKey.status == status)
        if needle := (q or "").strip():
            where.append(
                or_(
                    ApiKey.name.icontains(needle, autoescape=True),
                    ApiKey.client_code.icontains(needle, autoescape=True),
                )
            )
        if client_codes:
            where.append(ApiKey.client_code.in_(client_codes))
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
                .with_for_update()
            )
        )

    async def add(self, key: ApiKey, *, nested: bool = False) -> None:
        self._session.add(key)
        if nested:
            async with self._session.begin_nested():
                await self._session.flush()
        else:
            await self._session.flush()

    async def delete(self, key: ApiKey) -> None:
        await self._session.delete(key)
        await self._session.flush()
