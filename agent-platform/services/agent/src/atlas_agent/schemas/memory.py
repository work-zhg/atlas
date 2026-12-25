from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field, SkipValidation

__all__ = [
    "BackfillListOut",
    "BackfillOut",
    "BackfillSeenIn",
    "BackfillSeenOut",
    "EntryCreate",
    "EntryDetailOut",
    "EntryListOut",
    "EntryOut",
    "EntryRestoreIn",
    "EntryUpdate",
    "MemorySettingsIn",
    "MemorySettingsOut",
    "MoveIn",
    "PurgeOut",
    "RevisionListOut",
    "RevisionOut",
    "TopicDetailOut",
    "TopicListOut",
    "TopicOut",
    "TopicPatch",
    "WriteOut",
]


type MemorySource = Literal["user", "agent", "backfill"]
type EntryStatus = Literal["active", "deleted"]


class TopicOut(BaseModel):
    scope: str
    code: str
    description: str
    resident: bool
    version: int
    entry_count: int
    char_count: int
    over_limit: bool


class TopicListOut(BaseModel):
    data: list[TopicOut]
    topic_max_chars: int


class EntryOut(BaseModel):
    number: int
    content: str
    topic: str | None
    occurred_at: str
    source: MemorySource | None
    origin: dict[str, Any] | None = None
    status: EntryStatus
    superseded_by: int | None = None
    retired_at: str | None = None
    created_at: str | None = None


class TopicDetailOut(BaseModel):
    topic: TopicOut
    entries: list[EntryOut]


class EntryListOut(BaseModel):
    data: list[EntryOut]
    total: int


class EntryDetailOut(BaseModel):
    entry: EntryOut
    chain: list[EntryOut]


class TopicPatch(BaseModel):
    description: str | None = None
    resident: bool | None = None


class EntryCreate(BaseModel):
    topic: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1)
    topic_description: str | None = None
    resident: bool = False


class EntryUpdate(BaseModel):
    """更正：用新内容取代这一条（来源记为用户亲自，补记不会改动它）。"""

    content: str = Field(min_length=1)
    topic: str | None = None


class EntryRestoreIn(BaseModel):
    topic: str | None = None


class MoveIn(BaseModel):
    entries: list[int] = Field(min_length=1)
    to_topic: str


class WriteOut(BaseModel):
    number: int | None
    revision: str | None
    removed: list[int]


class PurgeOut(BaseModel):
    purged: list[int]


class RevisionOut(BaseModel):
    id: str
    kind: Literal["write", "undo", "restore", "move", "split"]
    topic: str | None
    removed: list[int]
    added: list[int]
    occurred_at: str
    source: MemorySource | None
    origin: dict[str, Any] | None = None
    undoes: str | None = None
    undone_by: str | None = None
    created_at: str


class RevisionListOut(BaseModel):
    data: list[RevisionOut]
    total: int


class MemorySettingsOut(BaseModel):
    paused: bool
    enabled: bool


class MemorySettingsIn(BaseModel):
    paused: bool


class BackfillWritten(TypedDict):
    """补记写进去的一条。"""

    scope: str
    topic: str
    number: int | None
    content: str
    removed: list[int]
    revision: str | None


class BackfillSplit(TypedDict):
    """补记把一个写满的主题拆成了哪几个。"""

    scope: str
    topic: str
    into: list[str]


class BackfillOut(BaseModel):
    id: UUID
    thread_id: UUID
    created_at: str
    seen_at: str | None
    written: Annotated[list[BackfillWritten], SkipValidation]
    split: Annotated[list[BackfillSplit], SkipValidation]


class BackfillListOut(BaseModel):
    data: list[BackfillOut]


class BackfillSeenOut(BaseModel):
    updated: int


class BackfillSeenIn(BaseModel):
    ids: list[UUID] | None = None
