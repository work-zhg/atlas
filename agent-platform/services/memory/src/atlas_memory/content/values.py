from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict

from ..db.models import Entry, Topic
from ..errors import Conflict, Invalid, VersionMismatch
from ..i18n import t

__all__ = [
    "EntryConflict",
    "EntryFilter",
    "SplitGroup",
    "SplitPlan",
    "TopicChange",
    "WriteRequest",
    "WriteResult",
    "check_attrs",
    "check_origin",
    "check_topic_code",
    "entry_view",
    "require_aware",
    "topic_view",
]

_ATTRS_MAX_BYTES = 4_096
_ORIGIN_MAX_BYTES = 2_048
_CONTROL = re.compile(r"[\x00-\x1f]")


def check_topic_code(code: str) -> str:
    if not code or len(code) > 64 or code != code.strip() or "/" in code or _CONTROL.search(code):
        raise Invalid(t("topic.codeFormat"))
    return code


def _check_json(value: Mapping[str, Any] | None, what: str, limit: int) -> dict[str, Any] | None:
    if value is None:
        return None
    if len(json.dumps(dict(value), ensure_ascii=False).encode()) > limit:
        raise Invalid(t("value.tooLarge", what=what, limit=limit))
    return dict(value)


def check_attrs(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return _check_json(value, t("field.attributes"), _ATTRS_MAX_BYTES) or {}


def check_origin(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return _check_json(value, t("field.origin"), _ORIGIN_MAX_BYTES)


def require_aware(ts: datetime, what: str) -> datetime:
    if ts.tzinfo is None:
        raise Invalid(t("value.noTimezone", what=what))
    return ts


@dataclass(frozen=True)
class WriteRequest:
    topic: str | None
    content: str | None
    remove: list[int]
    occurred_at: datetime
    source: str = ""
    origin: dict[str, Any] | None = None
    idempotency_key: str | None = None

    def checked_content(self, *, entry_max_chars: int, max_removes: int) -> str | None:
        require_aware(self.occurred_at, t("field.writtenAt"))
        if self.content is None and not self.remove:
            raise Invalid(t("write.nothing"))
        if len(self.remove) > max_removes:
            raise Invalid(t("write.tooManyRemoved", count=max_removes))
        if self.content is None:
            return None
        content = self.content.strip()
        if not content:
            raise Invalid(t("write.emptyContent"))
        if len(content) > entry_max_chars:
            raise Invalid(t("write.tooLong", count=entry_max_chars))
        if not self.topic:
            raise Invalid(t("write.noTopic"))
        return content


@dataclass(frozen=True)
class SplitGroup:
    code: str
    description: str
    entries: list[int]
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SplitPlan:
    expected_version: int
    groups: list[SplitGroup]

    @property
    def codes(self) -> list[str]:
        return [g.code for g in self.groups]

    def check(self, topic: Topic, active_numbers: Collection[int], taken: Collection[str]) -> None:
        if topic.version != self.expected_version:
            raise VersionMismatch(
                t(
                    "topic.changedMeanwhile",
                    code=topic.code,
                    expected=self.expected_version,
                    current=topic.version,
                ),
                topic=topic.code,
                version=topic.version,
            )
        if len(self.groups) < 2:
            raise Invalid(t("split.tooFew"))
        codes = [check_topic_code(code) for code in self.codes]
        if len(codes) != len(set(codes)):
            raise Invalid(t("split.duplicateCodes"))
        if clash := next((code for code in codes if code in taken), None):
            raise Conflict(t("topic.exists", code=clash), code="TOPIC_EXISTS")
        if any(not g.entries for g in self.groups):
            raise Invalid(t("split.emptyGroup"))
        listed = [n for g in self.groups for n in g.entries]
        active = set(active_numbers)
        if len(listed) != len(set(listed)) or set(listed) != active:
            raise Invalid(
                t("split.coverage"),
                code="SPLIT_COVERAGE",
                missing=sorted(active - set(listed)),
                unknown=sorted(set(listed) - active),
            )


class TopicChangeOut(TypedDict):
    topic: str
    version_before: int
    version_after: int


@dataclass(frozen=True)
class TopicChange:
    code: str
    version_before: int
    version_after: int

    def as_dict(self) -> TopicChangeOut:
        return {
            "topic": self.code,
            "version_before": self.version_before,
            "version_after": self.version_after,
        }


@dataclass(frozen=True)
class EntryFilter:
    status: str = "active"
    topic: str | None = None
    source: str | None = None
    origin: Mapping[str, Any] | None = None
    q: str | None = None
    limit: int = 100
    offset: int = 0


class TopicOut(TypedDict):
    code: str
    description: str
    attrs: dict[str, Any]
    status: str
    version: int
    entry_count: int
    char_count: int
    split_into: list[str] | None
    created_at: str
    updated_at: str


def topic_view(t: Topic) -> TopicOut:
    return {
        "code": t.code,
        "description": t.description,
        "attrs": dict(t.attrs or {}),
        "status": t.status,
        "version": t.version,
        "entry_count": t.entry_count,
        "char_count": t.char_count,
        "split_into": list(t.split_into) if t.split_into else None,
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
    }


class EntryOut(TypedDict):
    number: int
    content: str
    topic: str | None
    occurred_at: str
    source: str
    origin: dict[str, Any] | None
    status: str
    superseded_by: int | None
    retired_at: str | None
    created_at: str


def entry_view(e: Entry, topic_code: str | None) -> EntryOut:
    return {
        "number": e.number,
        "content": e.content,
        "topic": topic_code,
        "occurred_at": e.occurred_at.isoformat(),
        "source": e.source,
        "origin": e.origin,
        "status": e.status,
        "superseded_by": e.superseded_by,
        "retired_at": e.retired_at.isoformat() if e.retired_at else None,
        "created_at": e.created_at.isoformat(),
    }


class EntryConflict(TypedDict):
    """这次写入作废的原因：要删的条目已经有更新的信息。"""

    number: int
    current: int | None
    current_at: str


class WriteResult(TypedDict):
    """一次写入的结果：接口原样返回，也原样存在修订上供幂等重放。"""

    outcome: Literal["applied", "discarded"]
    revision: str | None
    added: EntryOut | None
    removed: list[int]
    skipped: list[int]
    changed: list[TopicChangeOut]
    conflicts: list[EntryConflict]
    reason: NotRequired[Literal["newer"]]
    replayed: NotRequired[bool]
