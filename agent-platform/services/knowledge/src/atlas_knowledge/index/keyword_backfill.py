from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy import select

from ..db.models import Dataset
from .keyword import KEYWORDS_PAYLOAD, rerank_keywords
from .loader import point_texts
from .versions import WriteTargets

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..runtime import Runtime

__all__ = ["backfill_keywords"]

_BATCH = 1000


def _keywords(texts: Mapping[str, tuple[str, str]]) -> dict[str, list[str]]:
    return {pid: rerank_keywords(embed) for pid, (_, embed) in texts.items()}


async def backfill_keywords(rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> int:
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
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里
        missing = {
            i: await store.points_missing(KEYWORDS_PAYLOAD, ["kind"])
            for i, store in enumerate(targets)
        }
        hits = list({h.id: h for found in missing.values() for h in found}.values())
        for start in range(0, len(hits), _BATCH):
            batch = hits[start : start + _BATCH]
            async with sm() as s:
                texts = await point_texts(s, batch)
            keywords = await asyncio.to_thread(_keywords, texts)
            wanted = {h.id for h in batch}
            # 逐个：一个库最多两三个索引版本，各在各的表或分区里
            for i, store in enumerate(targets):
                await store.set_payloads(
                    {
                        h.id: {KEYWORDS_PAYLOAD: keywords[h.id]}
                        for h in missing[i]
                        if h.id in wanted and h.id in keywords
                    }
                )

    ok, _failed = await TenantSweep.each(fetch, handle)
    return ok
