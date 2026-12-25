from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset
from .fields import FieldDef

if TYPE_CHECKING:
    from ..runtime import Runtime

__all__ = [
    "DatasetCreated",
    "DatasetDeleted",
    "DatasetEvents",
    "MetadataFieldDefined",
]


@dataclass(frozen=True)
class DatasetCreated:
    dataset: Dataset
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    actor: str


@dataclass(frozen=True)
class DatasetDeleted:
    dataset: Dataset


@dataclass(frozen=True)
class MetadataFieldDefined:
    dataset_uuid: UUID
    field: FieldDef


Handler = Callable[[AsyncSession, "Runtime", Any], Awaitable[None]]


class DatasetEvents:
    def __init__(self) -> None:
        self._handlers: dict[type, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    async def publish(self, session: AsyncSession, rt: Runtime, event: Any) -> None:
        # 逐个：登记的几个领域按先后处理同一个事件
        for handler in self._handlers[type(event)]:
            await handler(session, rt, event)
