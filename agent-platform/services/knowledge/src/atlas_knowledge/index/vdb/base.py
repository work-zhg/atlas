from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Hit", "VectorPoint", "VectorStore"]


@dataclass
class VectorPoint:
    id: str
    dense: list[float]
    sparse_indices: list[int]
    sparse_values: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class Hit:
    id: str
    score: float
    payload: dict[str, Any]
    vector: list[float] | None = None
    similarity: float | None = None


class VectorStore(ABC):
    def __init__(self, collection: str, partition: str | None = None) -> None:
        self.collection = collection
        self.partition = partition

    @property
    def shared(self) -> bool:
        return self.partition is not None

    @abstractmethod
    async def create(self, dim: int) -> bool: ...

    @abstractmethod
    async def add(self, points: list[VectorPoint]) -> None: ...

    @abstractmethod
    async def delete_by_ids(self, ids: list[str]) -> None: ...

    @abstractmethod
    async def delete_by_documents(self, document_uuids: list[str]) -> None: ...

    @abstractmethod
    async def delete(self) -> None: ...

    @abstractmethod
    async def set_enabled(self, ids: list[str], enabled: bool) -> None: ...

    @abstractmethod
    async def set_doc_payloads(self, payloads: dict[str, dict[str, Any]]) -> None: ...

    @abstractmethod
    async def ensure_index(self, key: str, kind: str) -> None: ...

    @abstractmethod
    async def point_ids(self) -> list[str]: ...

    @abstractmethod
    async def points_of(self, document_uuid: str) -> list[VectorPoint]: ...

    @abstractmethod
    async def points_missing(self, key: str, fields: list[str]) -> list[Hit]: ...

    @abstractmethod
    async def set_payloads(self, payloads: dict[str, dict[str, Any]]) -> None: ...

    @abstractmethod
    async def search_by_vector(
        self,
        vector: list[float],
        *,
        top_k: int,
        score_threshold: float | None = None,
        document_uuids: list[str] | None = None,
        conditions: Any = None,
        with_vectors: bool = True,
    ) -> list[Hit]: ...

    @abstractmethod
    async def search_by_full_text(
        self,
        indices: list[int],
        values: list[float],
        *,
        top_k: int,
        document_uuids: list[str] | None = None,
        conditions: Any = None,
    ) -> list[Hit]: ...

    @abstractmethod
    async def vectors(self, ids: list[str]) -> dict[str, list[float]]: ...
