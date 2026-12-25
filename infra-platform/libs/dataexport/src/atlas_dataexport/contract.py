from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "MANIFEST",
    "SCHEMA",
    "TENANT_COLUMN",
    "ExportColumn",
    "ExportView",
    "OnMissing",
    "ReadMode",
    "column_comment",
    "split_comment",
]

SCHEMA = "export"
MANIFEST = "manifest"
TENANT_COLUMN = "tenant_uuid"

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,50}$")
_COMMENT = re.compile(r"^(?P<title>.*?)(?:（(?P<unit>[^（）]+)）)?$", re.S)


class ReadMode(StrEnum):
    APPEND = "append"
    SNAPSHOT = "snapshot"
    MERGE = "merge"


class OnMissing(StrEnum):
    KEEP = "keep"
    DELETE = "delete"


@dataclass(frozen=True)
class ExportColumn:
    name: str
    title: str
    unit: str | None = None
    expr: str | None = None

    def __post_init__(self) -> None:
        if not _NAME.match(self.name):
            raise ValueError(f"列名不合规：{self.name}")
        if not self.title.strip():
            raise ValueError(f"列 {self.name} 没有中文名")


@dataclass(frozen=True)
class ExportView:
    name: str
    title: str
    description: str
    source: str
    columns: Sequence[ExportColumn]
    primary_key: Sequence[str]
    read_mode: ReadMode
    time_column: str | None = None
    on_missing: OnMissing = OnMissing.DELETE

    def __post_init__(self) -> None:
        if not _NAME.match(self.name) or self.name == MANIFEST:
            raise ValueError(f"视图名不合规：{self.name}")
        if not self.title.strip() or not self.description.strip():
            raise ValueError(f"视图 {self.name} 没有中文名或说明")
        names = [c.name for c in self.columns]
        if len(set(names)) != len(names):
            raise ValueError(f"视图 {self.name} 有重复的列")
        if TENANT_COLUMN not in names:
            raise ValueError(f"视图 {self.name} 没有 {TENANT_COLUMN}，不能导出")
        if not self.primary_key or not set(self.primary_key) <= set(names):
            raise ValueError(f"视图 {self.name} 的主键不在列里：{list(self.primary_key)}")
        needs_time = self.read_mode is not ReadMode.SNAPSHOT
        if needs_time != (self.time_column is not None):
            raise ValueError(f"视图 {self.name}：append / merge 要写 time_column，snapshot 不写")
        if self.time_column is not None and self.time_column not in names:
            raise ValueError(f"视图 {self.name} 的 {self.time_column} 不在列里")


def column_comment(title: str, unit: str | None) -> str:
    return f"{title}（{unit}）" if unit else title


def split_comment(comment: str) -> tuple[str, str | None]:
    m = _COMMENT.match(comment.strip())
    if m is None:
        return comment.strip(), None
    return m["title"].strip(), m["unit"]
