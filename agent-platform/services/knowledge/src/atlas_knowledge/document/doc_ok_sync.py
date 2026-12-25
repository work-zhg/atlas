from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy import select

from ..db.models import Dataset, Document
from ..index.versions import WriteTargets

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..runtime import Runtime

__all__ = ["sync_doc_ok"]


async def sync_doc_ok(rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> int:
    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sm() as s:
            rows = await s.execute(select(Dataset.uuid, Dataset.tenant_uuid))
            return [(u, t) for u, t in rows]

    async def handle(dataset_uuid: UUID) -> None:
        async with sm() as s:
            ds = await s.scalar(select(Dataset).where(Dataset.uuid == dataset_uuid))
            if ds is None:
                return
            targets = await WriteTargets.stores(s, rt, ds)
            docs = (await s.scalars(select(Document).where(Document.dataset_uuid == ds.uuid))).all()
            state = {str(doc.uuid): {"doc_ok": doc.available} for doc in docs}
            # 逐个：一个库最多两三个索引版本，各在各的表或分区里
            for store in targets:
                await store.set_doc_payloads(state)

    ok, _failed = await TenantSweep.each(fetch, handle)
    return ok
