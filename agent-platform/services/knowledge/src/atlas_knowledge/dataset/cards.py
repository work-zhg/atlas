"""给智能体看的知识库信息：名称、介绍、能检索的文档数、最近入库时间。

智能体编辑时列可选的库、运行时 knowledge_list 列集合里的库（知识集方案 §3.2）都用它。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset
from .repository import DatasetRepository

__all__ = ["DatasetCard", "dataset_cards"]


class DatasetCard(TypedDict):
    id: str
    name: str
    description: str
    icon: str
    #: 检索得到的：入库完成、启用、未归档、当前版本
    document_count: int
    updated_at: str | None


async def dataset_cards(session: AsyncSession, datasets: Sequence[Dataset]) -> list[DatasetCard]:
    """按传入的顺序。文档数只算检索得到的：入库完成、启用、未归档、当前版本。"""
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
                "updated_at": latest.isoformat() if latest else None,
            }
        )
    return out
