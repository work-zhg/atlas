"""AccessRepository：存取授权（kms_grant，一行 = 密钥 × 调用方 × 一种操作）。"""

from __future__ import annotations

import builtins
from collections.abc import Collection, Iterable
from uuid import UUID

from sqlalchemy import delete, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Grant

__all__ = ["AccessRepository"]


class AccessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def granted_on(
        self, key_uuids: Collection[UUID], caller: str, operation: str
    ) -> set[UUID]:
        """这些密钥里，有这一条授权的那几把。加解密时每次都查，走唯一索引。"""
        if not key_uuids:
            return set()
        rows = await self._session.scalars(
            select(Grant.key_uuid).where(
                Grant.key_uuid.in_(key_uuids),
                Grant.caller_code == caller,
                Grant.operation == operation,
            )
        )
        return set(rows)

    async def list(self, key_uuids: Collection[UUID]) -> list[tuple[UUID, str, str]]:
        """[(密钥, 调用方, 操作)]，按调用方排。"""
        rows = await self._session.execute(
            select(Grant.key_uuid, Grant.caller_code, Grant.operation)
            .where(Grant.key_uuid.in_(key_uuids))
            .order_by(Grant.caller_code)
        )
        return [(key, caller, op) for key, caller, op in rows.all()]

    async def callers(self) -> builtins.list[str]:
        return [
            *await self._session.scalars(
                select(Grant.caller_code).distinct().order_by(Grant.caller_code)
            )
        ]

    async def add(self, grants: Iterable[Grant]) -> None:
        self._session.add_all(grants)
        await self._session.flush()

    async def delete(self, key_uuid: UUID, pairs: Collection[tuple[str, str]]) -> None:
        """去掉这把密钥上的几条：[(调用方, 操作)]。"""
        await self._session.execute(
            delete(Grant).where(
                Grant.key_uuid == key_uuid,
                tuple_(Grant.caller_code, Grant.operation).in_(pairs),
            )
        )
