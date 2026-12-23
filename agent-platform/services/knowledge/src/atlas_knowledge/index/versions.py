"""写向量时写到哪些 collection（索引版本见 index_versions.py，后台重建见 rebuild.py）。

active 版本 + 其余 collection 还在的版本（构建中、待切换、已退役但保留用于回滚）。分段内容只有一份，
各版本只是向量不同；删除、开关、payload 变更也同步到这些 collection。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..dataset.fields import FieldDef
from ..dataset.metadata import MetadataSchema
from ..db.models import (
    Dataset,
    IndexVersion,
)
from ..runtime import Runtime
from .repository import IndexRepository
from .vdb import VectorStore

__all__ = ["Target", "WriteTargets"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    collection: str
    provider: str
    model: str
    dim: int


class WriteTargets:
    """写到哪些 collection：active 版本加上其余 collection 还在的版本。每一批都重新读一次，
    构建中途新建的版本从下一批起就写得到。"""

    @staticmethod
    def target(v: IndexVersion) -> Target:
        return Target(v.collection_name, v.embedding_provider, v.embedding_model, v.embedding_dim)

    @staticmethod
    async def live(session: AsyncSession, ds: Dataset) -> list[IndexVersion]:
        """collection 还在的版本，active 在前。"""
        return await IndexRepository(session).live(ds.uuid)

    @staticmethod
    async def of(session: AsyncSession, ds: Dataset) -> list[Target]:
        return [WriteTargets.target(v) for v in await WriteTargets.live(session, ds)]

    @staticmethod
    async def stores(session: AsyncSession, rt: Runtime, ds: Dataset) -> list[VectorStore]:
        return [rt.vectors.for_collection(t.collection) for t in await WriteTargets.of(session, ds)]

    @staticmethod
    def index_kind(f: FieldDef) -> str:
        """字段类型 → payload 索引的类型。"""
        return {"number": "float", "date": "datetime"}.get(f.type, "keyword")

    @staticmethod
    async def ensure(
        session: AsyncSession, rt: Runtime, target: Target, dataset_uuid: UUID
    ) -> VectorStore:
        """collection 的读写对象；第一次用时建好，带上库里全部元数据字段的路径索引。

        ★ 字段索引要和 collection 一起建：MetadataFieldDefined 只能给当时已有的 collection 补索引，
          之后才建的（第一次入库、重建出来的新版本）没有它，按元数据过滤就退化成全量扫描。
        """
        store = rt.vectors.for_collection(target.collection)
        if await store.create(target.dim):
            # 逐个：Qdrant 一次只能建一个字段的索引；只在新建 collection 时做
            for name, f in (await MetadataSchema(session).fields([dataset_uuid]))[
                str(dataset_uuid)
            ].items():
                await store.ensure_index(f"meta.{name}", WriteTargets.index_kind(f))
        return store
