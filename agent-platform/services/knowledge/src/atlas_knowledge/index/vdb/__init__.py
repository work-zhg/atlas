"""向量库工厂（同 Dify vdb/vector_factory.py）：按知识库取对应实现。P1 只有 Qdrant。"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from .base import Hit, VectorPoint, VectorStore
from .qdrant import QdrantStore

__all__ = ["Hit", "VectorFactory", "VectorPoint", "VectorStore", "VectorType", "collection_name"]


class VectorType(StrEnum):
    QDRANT = "qdrant"


def collection_name(dataset_uuid: Any) -> str:
    return f"kb_{str(dataset_uuid).replace('-', '')}"


class VectorFactory:
    def __init__(self, client: Any, vector_type: VectorType = VectorType.QDRANT) -> None:
        self._client = client
        self._type = vector_type
        #: 确认存在过的 collection（进程内，检索时省掉存在判断）
        self._known: set[str] = set()

    def for_collection(self, collection: str) -> VectorStore:
        if self._type is VectorType.QDRANT:
            return QdrantStore(self._client, collection, self._known)
        raise ValueError(f"不支持的向量库：{self._type}")
