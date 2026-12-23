"""主题与条目要的修订日志。实现在 revision/log.py —— 这里不认识修订表。"""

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
    """一次改动。只有编号和主题编码；唯一含原文的是写入的结果副本（result）。"""

    #: write | move | split | undo | restore
    kind: str
    topic_code: str | None
    occurred_at: datetime
    removed: list[int] = field(default_factory=list)
    added: list[int] = field(default_factory=list)
    source: str | None = None
    origin: dict[str, Any] | None = None
    detail: dict[str, Any] | None = None
    #: 写入的结果，同一个幂等键再来时照它返回
    result: WriteResult | None = None
    idempotency_key: str | None = None
    undoes: UUID | None = None
    #: 先于记录产生：条目上要记下是哪次修订加的、删的
    uuid: UUID = field(default_factory=uuid7)


class ChangeJournal(Protocol):
    async def replay(self, inst: MemoryInstance, idempotency_key: str) -> WriteResult | None:
        """这个幂等键第一次写入的结果；没写过为 None。"""
        ...

    async def record(self, inst: MemoryInstance, change: ChangeRecord) -> None: ...
