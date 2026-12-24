"""主题与条目的值对象、输入校验和对外的样子。"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict

from ..db.models import Entry, Topic
from ..errors import Conflict, Invalid, VersionMismatch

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
        raise Invalid("主题编码不合法：1–64 个字符，首尾不能是空白，不能含 / 和控制字符")
    return code


def _check_json(value: Mapping[str, Any] | None, what: str, limit: int) -> dict[str, Any] | None:
    if value is None:
        return None
    if len(json.dumps(dict(value), ensure_ascii=False).encode()) > limit:
        raise Invalid(f"{what}过大（上限 {limit} 字节）")
    return dict(value)


def check_attrs(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return _check_json(value, "扩展属性", _ATTRS_MAX_BYTES) or {}


def check_origin(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return _check_json(value, "出处", _ORIGIN_MAX_BYTES)


def require_aware(ts: datetime, what: str) -> datetime:
    if ts.tzinfo is None:
        raise Invalid(f"{what}必须带时区")
    return ts


@dataclass(frozen=True)
class WriteRequest:
    #: 新增条目的目标主题（只删除时可以不给）
    topic: str | None
    #: 新增的内容；None = 只删除（遗忘）
    content: str | None
    remove: list[int]
    occurred_at: datetime
    source: str = ""
    origin: dict[str, Any] | None = None
    idempotency_key: str | None = None

    def checked_content(self, *, entry_max_chars: int, max_removes: int) -> str | None:
        """核对这次写入，返回去掉首尾空白的新增内容（只遗忘时为 None）。"""
        require_aware(self.occurred_at, "写入时间")
        if self.content is None and not self.remove:
            raise Invalid("一次写入至少要删除一条或新增一条")
        if len(self.remove) > max_removes:
            raise Invalid(f"一次写入最多删除 {max_removes} 条")
        if self.content is None:
            return None
        content = self.content.strip()
        if not content:
            raise Invalid("新增的内容不能为空")
        if len(content) > entry_max_chars:
            raise Invalid(f"单条内容最多 {entry_max_chars} 个字符")
        if not self.topic:
            raise Invalid("新增条目要给出目标主题")
        return content


@dataclass(frozen=True)
class SplitGroup:
    code: str
    description: str
    entries: list[int]
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SplitPlan:
    """客户端给的拆分方案（§3.6）。"""

    #: 客户端分组时看到的主题版本号
    expected_version: int
    groups: list[SplitGroup]

    @property
    def codes(self) -> list[str]:
        return [g.code for g in self.groups]

    def check(self, topic: Topic, active_numbers: Collection[int], taken: Collection[str]) -> None:
        """active_numbers = 原主题的全部有效条目；taken = 方案里已被别的有效主题占用的编码。

        ★ 版本号不一致（分组期间有新的写入），或者没有正好覆盖原主题的全部有效条目，一律拒绝
          —— 客户端下次再拆。
        """
        if topic.version != self.expected_version:
            raise VersionMismatch(
                f"主题 {topic.code} 在分组期间有变化"
                f"（版本 {self.expected_version} → {topic.version}）",
                topic=topic.code,
                version=topic.version,
            )
        if len(self.groups) < 2:
            raise Invalid("拆分至少要分成两组")
        codes = [check_topic_code(code) for code in self.codes]
        if len(codes) != len(set(codes)):
            raise Invalid("分组的主题编码不能重复")
        if clash := next((code for code in codes if code in taken), None):
            raise Conflict(f"主题 {clash} 已存在", code="TOPIC_EXISTS")
        if any(not g.entries for g in self.groups):
            raise Invalid("每一组至少要有一条条目")
        listed = [n for g in self.groups for n in g.entries]
        active = set(active_numbers)
        if len(listed) != len(set(listed)) or set(listed) != active:
            raise Invalid(
                "分组没有正好覆盖原主题的全部有效条目",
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
    #: active | deleted | all
    status: str = "active"
    topic: str | None = None
    source: str | None = None
    #: 出处，按包含关系匹配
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
    #: 取代它的那条；None = 它是更晚才被删掉的
    current: int | None
    current_at: str


class WriteResult(TypedDict):
    """一次写入的结果：接口原样返回，也原样存在修订上供幂等重放。"""

    outcome: Literal["applied", "discarded"]
    #: 这次修订的 id（discarded、什么都没变时为 None）
    revision: str | None
    added: EntryOut | None
    #: 实际删除的条目编号（沿取代关系找到的那些）
    removed: list[int]
    #: 已被更早地遗忘、因而只做新增的编号
    skipped: list[int]
    #: 受影响主题写入前后的版本号
    changed: list[TopicChangeOut]
    conflicts: list[EntryConflict]
    #: 作废的原因
    reason: NotRequired[Literal["newer"]]
    #: 这个幂等键以前写过，这是当时的结果
    replayed: NotRequired[bool]
