from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from atlas_base import uuid7

from ..db.models import MemoryInstance
from .values import WriteResult

__all__ = ["ChangeJournal", "ChangeRecord"]


@dataclass(frozen=True)
class ChangeRecord:
    kind: str
    topic_code: str | None
    occurred_at: datetime
    removed: list[int] = field(default_factory=list)
    added: list[int] = field(default_factory=list)
    source: str | None = None
    origin: dict[str, Any] | None = None
    detail: dict[str, Any] | None = None
    result: WriteResult | None = None
    idempotency_key: str | None = None
    undoes: UUID | None = None
    uuid: UUID = field(default_factory=uuid7)


class ChangeJournal(Protocol):
    async def replay(self, inst: MemoryInstance, idempotency_key: str) -> WriteResult | None: ...

    async def record(self, inst: MemoryInstance, change: ChangeRecord) -> None: ...
