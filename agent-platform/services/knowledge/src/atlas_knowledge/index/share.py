from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy import select

from ..db.models import Dataset
from .index_versions import IndexVersions
from .repository import IndexRepository

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..runtime import Runtime

__all__ = ["drop_old_collections", "share_collections"]

logger = logging.getLogger(__name__)


async def _each_dataset(
    sm: async_sessionmaker[AsyncSession], handle: Callable[[AsyncSession, Dataset], Awaitable[None]]
) -> int:
    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sm() as s:
            rows = await s.execute(select(Dataset.uuid, Dataset.tenant_uuid).order_by(Dataset.id))
            return [(u, t) for u, t in rows]

    async def one(dataset_uuid: UUID) -> None:
        async with sm() as s:
            ds = await IndexRepository(s).dataset(dataset_uuid)
            if ds is not None:
                await handle(s, ds)

    _ok, failed = await TenantSweep.each(fetch, one)
    return failed


async def share_collections(rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    started = 0

    async def handle(s: AsyncSession, ds: Dataset) -> None:
        nonlocal started
        if await IndexVersions(s, rt).share(ds) is not None:
            started += 1

    failed = await _each_dataset(sm, handle)
    return started, failed


async def drop_old_collections(
    rt: Runtime, sm: async_sessionmaker[AsyncSession], *, execute: bool
) -> tuple[list[str], int]:
    names: list[str] = []

    async def handle(s: AsyncSession, ds: Dataset) -> None:
        versions = await IndexRepository(s).history(ds.uuid)
        if not any(v.status == "active" and v.shared_collection for v in versions):
            return
        # 逐个：一个库最多几个旧版本，各是一张表，向量库没有批量删表的接口
        for v in versions:
            if v.shared_collection or v.status not in ("retired", "failed"):
                continue
            if execute:
                await rt.vectors.for_version(v).delete()
                v.delete()
                await s.commit()
            names.append(v.collection_name)

    failed = await _each_dataset(sm, handle)
    return names, failed
