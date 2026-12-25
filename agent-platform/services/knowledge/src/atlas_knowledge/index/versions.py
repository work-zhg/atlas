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
from .vdb import Place, VectorStore, place_of

__all__ = ["Target", "WriteTargets"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    place: Place
    provider: str
    model: str
    dim: int


class WriteTargets:
    @staticmethod
    def target(v: IndexVersion) -> Target:
        return Target(place_of(v), v.embedding_provider, v.embedding_model, v.embedding_dim)

    @staticmethod
    async def live(session: AsyncSession, ds: Dataset) -> list[IndexVersion]:
        return await IndexRepository(session).live(ds.uuid)

    @staticmethod
    async def of(session: AsyncSession, ds: Dataset) -> list[Target]:
        return [WriteTargets.target(v) for v in await WriteTargets.live(session, ds)]

    @staticmethod
    async def stores(session: AsyncSession, rt: Runtime, ds: Dataset) -> list[VectorStore]:
        return [rt.vectors.for_collection(*t.place) for t in await WriteTargets.of(session, ds)]

    @staticmethod
    def index_kind(f: FieldDef) -> str:
        return {"number": "float", "date": "datetime"}.get(f.type, "keyword")

    @staticmethod
    async def ensure(
        session: AsyncSession, rt: Runtime, target: Target, dataset_uuid: UUID
    ) -> VectorStore:
        store = rt.vectors.for_collection(*target.place)
        if await store.create(target.dim) or store.shared:
            # 逐个：Qdrant 一次只能建一个字段的索引；已经有的跳过
            for name, f in (await MetadataSchema(session).fields([dataset_uuid]))[
                str(dataset_uuid)
            ].items():
                await store.ensure_index(f"meta.{name}", WriteTargets.index_kind(f))
        return store
