"""IndexedDataset：要检索的一个知识库，连同查它的哪个索引版本。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from ..db.models import Dataset, IndexVersion
from ..index.vdb import Place, place_of

__all__ = ["IndexedDataset"]


@dataclass(frozen=True)
class IndexedDataset:
    """模型、向量在哪由索引版本定：平时是在用的版本，召回测试可以指定别的版本。知识库本身不存这些。"""

    uuid: UUID
    name: str
    description: str
    doc_form: str
    retrieval_config: dict[str, Any]
    embedding_provider: str
    embedding_model: str
    place: Place

    @classmethod
    def of(cls, ds: Dataset, version: IndexVersion) -> IndexedDataset:
        return cls(
            uuid=ds.uuid,
            name=ds.name,
            description=ds.description,
            doc_form=ds.doc_form,
            retrieval_config=ds.retrieval_config,
            embedding_provider=version.embedding_provider,
            embedding_model=version.embedding_model,
            place=place_of(version),
        )
