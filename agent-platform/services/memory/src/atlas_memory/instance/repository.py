"""读写 mem_scope、mem_instance。"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import MemoryInstance, Scope
from ..db.queries import json_contains
from .key import ScopeKey

__all__ = ["InstanceRepository", "ScopeRepository"]


class ScopeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def all(self) -> list[Scope]:
        return list((await self._session.scalars(select(Scope).order_by(Scope.id))).all())

    async def by_code(self, code: str) -> Scope | None:
        return await self._session.scalar(select(Scope).where(Scope.code == code))

    async def add(self, scope: Scope) -> None:
        self._session.add(scope)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()


class InstanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find(self, scope: Scope, key: ScopeKey) -> MemoryInstance | None:
        return await self._session.scalar(
            select(MemoryInstance).where(
                MemoryInstance.scope_uuid == scope.uuid,
                MemoryInstance.key_text == key.canonical(),
            )
        )

    async def lock(self, scope: Scope, key: ScopeKey, *, create: bool) -> MemoryInstance | None:
        """锁住实例行（不存在且 create 时先建）。

        ★ populate_existing：实例行可能在加锁前就被读进了会话（权限检查），那时的计数器
          可能已被别的事务推进 —— 必须以加锁后读到的为准。
        """
        key_text = key.canonical()
        if create:
            now = utcnow()
            await self._session.execute(
                pg_insert(MemoryInstance)
                .values(
                    # ★ 插入语句不经 flush，租户要自己写（查询才自动过滤）
                    tenant_uuid=TenantScope.require(),
                    uuid=uuid7(),
                    scope_uuid=scope.uuid,
                    key=dict(key.values),
                    key_text=key_text,
                    version_seq=0,
                    entry_seq=0,
                    uc_registered=False,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["tenant_uuid", "scope_uuid", "key_text"])
            )
        return await self._session.scalar(
            select(MemoryInstance)
            .where(MemoryInstance.scope_uuid == scope.uuid, MemoryInstance.key_text == key_text)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def list(
        self,
        scope: Scope,
        partial: Mapping[str, str],
        *,
        only: Collection[UUID] | None,
        limit: int,
    ) -> list[MemoryInstance]:
        stmt = select(MemoryInstance).where(MemoryInstance.scope_uuid == scope.uuid)
        if partial:
            stmt = stmt.where(json_contains(MemoryInstance.key, partial))
        if only is not None:
            # ★ 放进查询条件而不是取回来再筛：先截断再筛会漏掉排在后面、本来能看的实例
            stmt = stmt.where(MemoryInstance.uuid.in_(only))
        rows = await self._session.scalars(stmt.order_by(MemoryInstance.id).limit(limit))
        return [*rows.all()]

    async def delete(self, instance: MemoryInstance) -> None:
        await self._session.delete(instance)
        await self._session.flush()
