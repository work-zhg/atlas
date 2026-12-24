"""向量库抽象（同 Dify core/rag/datasource/vdb/vector_base.py 的 VectorStore）。

一个实例对应一个索引版本的向量：共用表里它的分区，或者（共用之前建的）它自己的整张表。
上层（入库、检索）只认这个接口，不用管是哪一种，换向量库也不动上层。

point 的 payload 约定：
    kind           segment | child | summary（检索入口类型，§5.5）
    segment_uuid   命中后回到哪个分段（父子模式下是父分段）
    document_uuid / dataset_uuid
    enabled        分段级开关
    doc_ok         文档级可用（启用、未归档）—— 文档状态变化时按 document_uuid 批量改
    meta           文档业务元数据 {字段名: 值}（§7.2）
    is_current     是否当前版本；valid_from / valid_to 生效区间（epoch 秒，没有就不写）（§7.5）
检索永远带 enabled = doc_ok = true 过滤。文档级字段（doc_ok、meta、版本时效）变化时
只按 document_uuid 改 payload，不重新向量化。
"""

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


class VectorStore(ABC):
    def __init__(self, collection: str, partition: str | None = None) -> None:
        self.collection = collection
        #: 共用表里的分区（索引版本的 uuid）；None = 整张表都是它的
        self.partition = partition

    @property
    def shared(self) -> bool:
        return self.partition is not None

    @abstractmethod
    async def create(self, dim: int) -> bool:
        """建 collection（带基础字段的索引；已存在则跳过）。→ 这次是不是新建的。"""

    @abstractmethod
    async def add(self, points: list[VectorPoint]) -> None:
        """写入或覆盖（point id 相同即覆盖）。"""

    @abstractmethod
    async def delete_by_ids(self, ids: list[str]) -> None: ...

    @abstractmethod
    async def delete_by_documents(self, document_uuids: list[str]) -> None: ...

    @abstractmethod
    async def delete(self) -> None:
        """删这个版本的全部向量：共用表里只删它的分区，自己的表整张删。"""

    @abstractmethod
    async def set_enabled(self, ids: list[str], enabled: bool) -> None: ...

    @abstractmethod
    async def set_doc_payloads(self, payloads: dict[str, dict[str, Any]]) -> None:
        """{文档 id: 要覆盖的 payload 键}，批量写（元数据、可用、版本时效变更）。

        值为 None = 删掉这个键。
        """

    @abstractmethod
    async def ensure_index(self, key: str, kind: str) -> None:
        """建 payload 索引（kind：keyword | float | bool | datetime）；已存在则跳过。"""

    @abstractmethod
    async def point_ids(self) -> list[str]:
        """这个版本所有 point 的 id（重建索引后清理孤儿 point 用）。"""

    @abstractmethod
    async def points_of(self, document_uuid: str) -> list[VectorPoint]:
        """一份文档的全部 point，带向量和 payload（原样拷到另一个版本用）。"""

    @abstractmethod
    async def points_missing(self, key: str, fields: list[str]) -> list[Hit]:
        """payload 里没有 key 的 point（只带 fields 这几个 payload 字段；修数据、回填用）。"""

    @abstractmethod
    async def set_payloads(self, payloads: dict[str, dict[str, Any]]) -> None:
        """{point id: 要覆盖的 payload 键}，批量写；只增改这些键，不动别的。

        （分段级元数据覆盖、回填用）
        """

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
    ) -> list[Hit]:
        """with_vectors：命中里带不带稠密向量（重排、MMR 要用；不用时别取：一个点几百个浮点数）。"""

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
    async def vectors(self, ids: list[str]) -> dict[str, list[float]]:
        """取 point 的稠密向量（加权重排给全文命中补算余弦用）。"""
