"""向量库工厂（同 Dify vdb/vector_factory.py）：按索引版本取对应实现。P1 只有 Qdrant。

一个索引版本的向量放在哪（doc/design/knowledge-shared-collection-design.html）：
    共用表   kb_t{租户}_{模型}_{摘要}：一个企业、一个向量模型一张，里面按索引版本分区
    自己的表 kb_{库} / kb_{库}_v{版本}：共用之前建的版本，迁完以后去掉
"""

from __future__ import annotations

import hashlib
import re
from enum import StrEnum
from typing import Any, NamedTuple, Protocol
from uuid import UUID

from .base import Hit, VectorPoint, VectorStore
from .qdrant import QdrantStore, QueryBatch

__all__ = [
    "Hit",
    "Place",
    "QueryBatch",
    "VectorFactory",
    "VectorPoint",
    "VectorStore",
    "VectorType",
    "collection_name",
    "place_of",
    "shared_collection_name",
]


class VectorType(StrEnum):
    QDRANT = "qdrant"


class Place(NamedTuple):
    """一个索引版本的向量在哪：哪张表、表里的哪个分区。partition = None：整张表都是它的。"""

    collection: str
    partition: str | None = None


class _Version(Protocol):
    """db.models.IndexVersion 里用得到的几列（这一层不认识数据库的表）。"""

    uuid: Any
    collection_name: Any
    shared_collection: Any


def place_of(version: _Version) -> Place:
    if version.shared_collection:
        return Place(version.shared_collection, str(version.uuid))
    return Place(version.collection_name)


def collection_name(dataset_uuid: Any) -> str:
    return f"kb_{str(dataset_uuid).replace('-', '')}"


def _tenant_prefix(tenant_uuid: UUID) -> str:
    # t 不是十六进制字符：不会和 kb_{库} 撞名
    return f"kb_t{tenant_uuid.hex}_"


def shared_collection_name(tenant_uuid: UUID, provider: str, model: str, dim: int) -> str:
    """企业 × 向量模型 → 共用表的名字。中间一段是给人看的，靠末尾的摘要区分。"""
    slug = re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")[:40]
    digest = hashlib.blake2b(f"{provider}\0{model}\0{dim}".encode(), digest_size=6).hexdigest()
    return f"{_tenant_prefix(tenant_uuid)}{slug}_{digest}"


class VectorFactory:
    def __init__(self, client: Any, vector_type: VectorType = VectorType.QDRANT) -> None:
        self._client = client
        self._type = vector_type
        #: 确认存在过的 collection（进程内，检索时省掉存在判断）
        self._known: set[str] = set()
        #: collection → 已经建好的 payload 索引（进程内，每批写入前省掉一次查询）
        self._indexed: dict[str, set[str]] = {}

    def for_collection(
        self, collection: str, partition: str | None = None, *, batch: QueryBatch | None = None
    ) -> VectorStore:
        if self._type is VectorType.QDRANT:
            return QdrantStore(
                self._client,
                collection,
                self._known,
                partition=partition,
                indexed=self._indexed,
                batch=batch,
            )
        raise ValueError(f"不支持的向量库：{self._type}")

    def for_version(self, version: _Version) -> VectorStore:
        return self.for_collection(*place_of(version))

    def batch(self) -> QueryBatch:
        """一次检索用一个：同时发起的查询，同一张表的合成一次请求。"""
        return QueryBatch(self._client, self._known)

    async def drop_shared(self, tenant_uuid: UUID) -> int:
        """删这个企业的全部共用表。→ 删了几张。

        ★ 按名字的前缀找，不看索引版本：库都删光以后，版本行没有了，表还在。
        """
        prefix = _tenant_prefix(tenant_uuid)
        found = [
            c.name
            for c in (await self._client.get_collections()).collections
            if c.name.startswith(prefix)
        ]
        # 逐个：向量库没有批量删 collection 的接口，一个企业只有一到三张
        for name in found:
            await self.for_collection(name).delete()
        return len(found)
