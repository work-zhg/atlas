from __future__ import annotations

import hashlib
import re
from enum import StrEnum
from typing import Any, NamedTuple, Protocol
from uuid import UUID

from .base import Hit, VectorPoint, VectorStore
from .qdrant import QdrantSearch, QdrantStore, QueryBatch, Searches

__all__ = [
    "Hit",
    "Place",
    "QdrantSearch",
    "QueryBatch",
    "Searches",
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
    collection: str
    partition: str | None = None


class _Version(Protocol):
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
    return f"kb_t{tenant_uuid.hex}_"


def shared_collection_name(tenant_uuid: UUID, provider: str, model: str, dim: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")[:40]
    digest = hashlib.blake2b(f"{provider}\0{model}\0{dim}".encode(), digest_size=6).hexdigest()
    return f"{_tenant_prefix(tenant_uuid)}{slug}_{digest}"


class VectorFactory:
    def __init__(
        self, client: Any, search: Searches, vector_type: VectorType = VectorType.QDRANT
    ) -> None:
        self._client = client
        self._search = search
        self._type = vector_type
        self._known: set[str] = set()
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
                batch=batch or self.batch(),
            )
        raise ValueError(f"不支持的向量库：{self._type}")

    def for_version(self, version: _Version) -> VectorStore:
        return self.for_collection(*place_of(version))

    def batch(self) -> QueryBatch:
        return QueryBatch(self._client, self._known, self._search)

    async def aclose(self) -> None:
        await self._search.aclose()
        await self._client.close()

    async def drop_shared(self, tenant_uuid: UUID) -> int:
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
