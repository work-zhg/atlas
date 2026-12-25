from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from ..db.models import Dataset, IndexVersion
from ..index.vdb import Place, place_of

__all__ = ["IndexedDataset"]


@dataclass(frozen=True)
class IndexedDataset:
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
