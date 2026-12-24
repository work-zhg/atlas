"""修数据：给老的 point 补上加权重排的关键词（向量库 payload 的 kw）。

入库时把关键词存进 payload 是 2026-12-16 加的。这之前入库的 point 没有：检索照样能用（重排时现算），
只是慢 —— 查几十个库的混合检索，一次光分词就要几秒。跑一次这条命令补上：

    python -m atlas_knowledge backfill-keywords

做法：逐个库（进入它的租户），每个还在写的索引版本找出没有 kw 的 point，按 point 从库里取建向量用的
文本（同检索），算关键词、批量写回。不重新向量化。

★ 能重做：只补缺的。同一个库的几个索引版本 point id 一样，文本只取一次、关键词只算一次。
"""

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

#: 一批取多少个 point 的文本（IN 查询的长度）
_BATCH = 1000


def _keywords(texts: Mapping[str, tuple[str, str]]) -> dict[str, list[str]]:
    return {pid: rerank_keywords(embed) for pid, (_, embed) in texts.items()}


async def backfill_keywords(rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> int:
    """→ 处理了几个库。"""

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
