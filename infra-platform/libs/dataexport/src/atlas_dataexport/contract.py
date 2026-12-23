"""约定本身：一张导出视图怎么描述。业务系统按它写，数据平台按它读。"""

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

#: 导出视图和清单都在这个 schema 里；数据平台的只读账号只有它的权限
SCHEMA = "export"
#: 清单：每张导出视图一行
MANIFEST = "manifest"
#: 每张导出视图都要有的一列
TENANT_COLUMN = "tenant_uuid"

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,50}$")
_COMMENT = re.compile(r"^(?P<title>.*?)(?:（(?P<unit>[^（）]+)）)?$", re.S)


class ReadMode(StrEnum):
    #: 一件事一行、写进去就不改：按 time_column 取一天
    APPEND = "append"
    #: 几万行以内、会改也会删的小表：每天整张拍一份
    SNAPSHOT = "snapshot"
    #: 行数多、写完还会改：按 time_column（更新时间）取变过的行，按主键覆盖
    MERGE = "merge"


class OnMissing(StrEnum):
    """源里的行没了怎么算。"""

    #: 到期清理：分析库保留
    KEEP = "keep"
    #: 业务上删了：分析库里也不再有
    DELETE = "delete"


@dataclass(frozen=True)
class ExportColumn:
    name: str
    #: 中文名，报表平台拿它当字段的显示名
    title: str
    #: 单位，如 元、毫秒、个
    unit: str | None = None
    #: 取值的 SQL 表达式；不写就是同名的列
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
    #: FROM 后面的部分：一张表，或带 JOIN 的几张表
    source: str
    columns: Sequence[ExportColumn]
    primary_key: Sequence[str]
    read_mode: ReadMode
    #: append 按它取一天；merge 按它取变过的行；snapshot 不用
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
    """「费用」「元」→「费用（元）」。报表平台、分析库里的字段注释都是这个写法。"""
    return f"{title}（{unit}）" if unit else title


def split_comment(comment: str) -> tuple[str, str | None]:
    """「费用（元）」→（费用，元）。"""
    m = _COMMENT.match(comment.strip())
    if m is None:
        return comment.strip(), None
    return m["title"].strip(), m["unit"]
