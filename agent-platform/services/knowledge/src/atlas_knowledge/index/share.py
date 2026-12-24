"""把已有的库从「一个版本一张表」搬进共用表
（doc/design/knowledge-shared-collection-design.html §10）。

    python -m atlas_knowledge share-collections            给每个库建一个同模型的新版本，
                                                           worker 拷向量，拷完一个切一个
    python -m atlas_knowledge drop-old-collections         列出可以删的旧表（只看不删）
    python -m atlas_knowledge drop-old-collections --yes   观察期过后，删掉这些旧表

★ 都能重做：已经在共用表里的、正在构建新版本的库跳过。
★ 搬完以后旧版本退役保留、继续双写，有问题在索引版本里切回去；删了旧表就切不回去了。
"""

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
    """逐个库，进入它的租户。→ 失败了几个。"""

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
    """→（开始搬的库数，失败的库数）。搬是 worker 做的，这里只建版本、投递。"""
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
    """已经在用共用表的库，删它退役的、构建失败的旧表。→（旧表的名字，失败的库数）。

    ★ 待切换（ready）、构建中的不动：是有人正要用的。
    """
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
                await s.commit()  # 一张一提交：后面的失败不影响已经删掉的
            names.append(v.collection_name)

    failed = await _each_dataset(sm, handle)
    return names, failed
