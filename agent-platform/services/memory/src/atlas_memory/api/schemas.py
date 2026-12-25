from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "MoveIn",
    "RegisterIn",
    "RestoreIn",
    "ScopeCreate",
    "ScopePatch",
    "SplitGroupIn",
    "SplitIn",
    "TopicCreate",
    "TopicPatch",
    "TopicsLoadIn",
    "UndoIn",
    "WriteIn",
]

TOPIC_BATCH_MAX = 200


class ScopeCreate(BaseModel):
    code: str
    description: str = ""
    key_fields: list[str]
    check_permission: bool = False
    data_code: str | None = None


class ScopePatch(BaseModel):
    description: str | None = None
    check_permission: bool | None = None
    data_code: str | None = None


class RegisterIn(BaseModel):
    owner_uid: str = Field(min_length=1, max_length=64)


class TopicCreate(BaseModel):
    code: str
    description: str = ""
    attrs: dict[str, Any] = Field(default_factory=dict)


class TopicPatch(BaseModel):
    description: str | None = None
    attrs: dict[str, Any] | None = None


class TopicsLoadIn(BaseModel):
    codes: list[str] = Field(max_length=TOPIC_BATCH_MAX)


class WriteIn(BaseModel):
    """一次写入：删除若干旧条目 + 至多新增一条，在一个事务里完成（§3.5）。"""

    topic: str | None = None
    content: str | None = None
    remove: list[int] = Field(default_factory=list)
    occurred_at: datetime
    source: str = Field(default="", max_length=32)
    origin: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class MoveIn(BaseModel):
    entries: list[int]
    to_topic: str


class SplitGroupIn(BaseModel):
    code: str
    description: str = ""
    attrs: dict[str, Any] = Field(default_factory=dict)
    entries: list[int]


class SplitIn(BaseModel):
    expected_version: int
    groups: list[SplitGroupIn]


class UndoIn(BaseModel):
    source: str = Field(default="", max_length=32)
    origin: dict[str, Any] | None = None


class RestoreIn(BaseModel):
    topic: str | None = None
    source: str = Field(default="", max_length=32)
    origin: dict[str, Any] | None = None
