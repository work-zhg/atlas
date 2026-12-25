from __future__ import annotations

from collections.abc import Sequence
from typing import TypedDict

from atlas_base import iso
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset
from .repository import DatasetRepository

__all__ = ["DatasetCard", "dataset_cards"]


class DatasetCard(TypedDict):
    id: str
    name: str
    description: str
    icon: str
    document_count: int
    updated_at: str | None


async def dataset_cards(session: AsyncSession, datasets: Sequence[Dataset]) -> list[DatasetCard]:
    stats = await DatasetRepository(session).searchable([d.uuid for d in datasets])
    out: list[DatasetCard] = []
    for d in datasets:
        count, latest = stats.get(d.uuid, (0, None))
        out.append(
            {
                "id": str(d.uuid),
                "name": d.name,
                "description": d.description,
                "icon": d.icon,
                "document_count": count,
                "updated_at": iso(latest),
            }
        )
    return out
