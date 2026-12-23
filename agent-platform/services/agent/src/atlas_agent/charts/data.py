"""图表 · 取数（c4-model/agent/chart/code-chart-data.html）。

把出图单里的数据读成带列类型的 ChartData。两种给法，恰好其一：

    InlineRows      直接给的若干行（≤ 1,000）：已经在模型上下文里的查询结果、用户贴的表格
    WorkspaceFile   会话工作区里的 CSV / JSON（≤ 5,000 行、≤ 2 MB）：数据多、或本来就是
                    Shell 汇总出来的

第二种存在是因为 token：模型每写一行都要花输出 token、还一直占着上下文，1,000 行大约三四万 token。

★ 路径和文件工具同一道关卡（PathGate）：相对路径按会话的工作目录，/data/… 也认，跳不出这个会话能读的
  范围。文件经工作区组件读（这个人的沙箱在跑时经沙箱，否则直连对象存储）。
★ 本机 CLI 写在用户电脑上的文件平台读不到：没有文件读取器，只能直接给。
★ 先看大小再读：超过 2 MB 不读进内存。

它不检查列是不是图要的（出图），也不做汇总、过滤 —— 数据太多就按上限退回，让模型先汇总。
"""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from ..providers.filesystem.paths import PathEscape
from ..providers.filesystem.workspace import FileTooLarge
from .issue import ChartIssue, IssueCategory

__all__ = [
    "ChartData",
    "ChartDataLoader",
    "Column",
    "DataLimits",
    "DataSource",
    "InlineRows",
    "WorkspaceFile",
    "WorkspaceReader",
    "as_number",
]

logger = logging.getLogger(__name__)


class WorkspaceReader(Protocol):
    """会话工作区（Workspace.aread_bytes）：越界抛 PathEscape、不存在抛 FileNotFoundError、超限抛
    FileTooLarge。"""

    async def aread_bytes(self, path: str, *, max_bytes: int) -> bytes: ...


@dataclass(frozen=True)
class DataLimits:
    inline_rows: int = 1_000
    file_rows: int = 5_000
    file_bytes: int = 2 * 1024 * 1024
    #: 一个单元格的文字
    cell_chars: int = 200
    columns: int = 50


@dataclass(frozen=True)
class InlineRows:
    #: 模型给的原样（还没核对形状）
    rows: Any


@dataclass(frozen=True)
class WorkspaceFile:
    path: str


DataSource = InlineRows | WorkspaceFile


@dataclass(frozen=True)
class Column:
    name: str
    type: Literal["number", "text"]


@dataclass(frozen=True)
class ChartData:
    """读好的数据：列（名字、类型）、行、来自哪里。

    行里的值是原样（CSV 都是文字），出图按字段槽转数值。
    """

    columns: list[Column]
    rows: list[dict[str, Any]]
    #: {"kind": "inline"} 或 {"kind": "file", "path": …}
    origin: dict[str, Any]
    #: 每一列里不是数字的行号（从 1 数）：数值槽映射到文字列时，报错指到行
    not_numbers: dict[str, list[int]] = field(default_factory=dict)

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)

    def names(self) -> list[str]:
        return [c.name for c in self.columns]


# ════════════════════════════════ 列类型（ColumnTypes） ════════════════════════════════

_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


def _is_null(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def as_number(value: Any) -> int | float | None:
    """数字或像数字的文字 → 数值；别的 → None。「2026-01」这样的不算。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        text = value.strip()
        if not _NUMBER.fullmatch(text):
            return None
        number = float(text)
        if not math.isfinite(number):
            return None
        return int(number) if number.is_integer() and _looks_int(text) else number
    return None


def _looks_int(text: str) -> bool:
    return not any(c in text for c in ".eE")


class ColumnTypes:
    """推断列类型：一整列都是数字（空值不算）才算数值列，否则是文字列。"""

    @staticmethod
    def infer(
        names: list[str], rows: list[dict[str, Any]]
    ) -> tuple[list[Column], dict[str, list[int]]]:
        """一整列都是数字（空值不算）才算数值列；记下每列里不是数字的行号。"""
        columns: list[Column] = []
        not_numbers: dict[str, list[int]] = {}
        for name in names:
            bad = [
                i
                for i, row in enumerate(rows, start=1)
                if not _is_null(row.get(name)) and as_number(row.get(name)) is None
            ]
            filled = any(not _is_null(row.get(name)) for row in rows)
            columns.append(Column(name, "number" if filled and not bad else "text"))
            if bad:
                not_numbers[name] = bad
        return columns, not_numbers


# ════════════════════════════════ 读取 ════════════════════════════════


class _Bad(Exception):
    def __init__(self, issue: ChartIssue) -> None:
        super().__init__(issue.message)
        self.issue = issue


def _data_issue(path: str, message: str, hint: str = "") -> _Bad:
    return _Bad(ChartIssue(IssueCategory.DATA, path, message, hint))


def _limit_issue(path: str, message: str, hint: str) -> _Bad:
    return _Bad(ChartIssue(IssueCategory.LIMIT, path, message, hint))


class CsvReader:
    """CSV 文件 → 行。"""

    @staticmethod
    def read(text: str, path: str) -> list[dict[str, Any]]:
        """UTF-8（带 BOM 也认），第一行是列名，逗号分隔；空单元格读成空值。不做类型转换。"""
        reader = csv.reader(io.StringIO(text))
        header = next(reader, None)
        if not header or not any(h.strip() for h in header):
            raise _data_issue("data_file", f"CSV {path} 是空的", "第一行要是列名")
        names = [h.strip() for h in header]
        if len(set(names)) != len(names) or "" in names:
            raise _data_issue(
                "data_file", f"CSV {path} 的列名有空的或重复的", "每一列要有不同的名字"
            )
        rows: list[dict[str, Any]] = []
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue  # 空行
            rows.append(
                {
                    name: (cells[i] if i < len(cells) and cells[i].strip() else None)
                    for i, name in enumerate(names)
                }
            )
        return rows


class JsonReader:
    """JSON 文件 → 行：要求对象数组。"""

    @staticmethod
    def read(text: str, path: str) -> list[Any]:
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            raise _data_issue(
                "data_file", f"JSON {path} 解析不了：{exc.msg}（第 {exc.lineno} 行）"
            ) from exc
        if not isinstance(value, list):
            raise _data_issue(
                "data_file", f"JSON {path} 要是对象数组", '形如 [{"month": "1月", "amount": 82}, …]'
            )
        return value


class ChartDataLoader:
    """取数的入口。所有问题都翻成 ChartIssue（类别 data / limit），由出图交给回执。"""

    def __init__(self, limits: DataLimits | None = None) -> None:
        self.limits = limits or DataLimits()

    async def load(
        self, source: DataSource, files: WorkspaceReader | None
    ) -> ChartData | ChartIssue:
        try:
            if isinstance(source, InlineRows):
                rows = self._inline(source.rows, can_file=files is not None)
                origin: dict[str, Any] = {"kind": "inline"}
            else:
                rows = await self._file(source.path, files)
                origin = {"kind": "file", "path": source.path}
            return self._shape(rows, origin)
        except _Bad as bad:
            return bad.issue

    def _inline(self, rows: Any, *, can_file: bool) -> list[Any]:
        if isinstance(rows, Mapping) or (isinstance(rows, str) and rows.strip().startswith("http")):
            raise _data_issue(
                "data",
                "不支持远程取数：数据不能写成网址",
                "直接给对象数组，或给工作区里的文件路径 data_file"
                if can_file
                else "直接给对象数组",
            )
        if not isinstance(rows, list):
            raise _data_issue(
                "data", "data 要是对象数组", '形如 [{"month": "1月", "amount": 82}, …]'
            )
        if len(rows) > self.limits.inline_rows:
            raise _limit_issue(
                "data",
                f"数据 {len(rows):,} 行，超过直接给的上限 {self.limits.inline_rows:,} 行",
                "先汇总，或写成文件再用 data_file 给路径" if can_file else "先汇总再画",
            )
        return rows

    async def _file(self, path: Any, files: WorkspaceReader | None) -> list[Any]:
        if files is None:
            raise _data_issue(
                "data_file",
                "这里读不到工作区里的文件",
                "请用 data 直接给数据",
            )
        if not isinstance(path, str) or not path.strip():
            raise _data_issue("data_file", "data_file 要写文件路径")
        path = path.strip()
        suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
        if suffix not in ("csv", "json"):
            raise _data_issue(
                "data_file", f"只支持 CSV 和 JSON：{path}", "其他格式先用命令转成 CSV"
            )
        try:
            raw = await files.aread_bytes(path, max_bytes=self.limits.file_bytes)
        except PathEscape as exc:
            raise _data_issue("data_file", str(exc), "只能读这个会话工作区里的文件") from exc
        except FileNotFoundError as exc:
            raise _data_issue(
                "data_file", f"文件 {path} 不存在", "先确认路径，相对路径按会话的工作目录算"
            ) from exc
        except FileTooLarge as exc:
            raise _limit_issue(
                "data_file",
                f"文件 {path} 有 {exc.size / 1024 / 1024:.1f} MB，超过上限 "
                f"{self.limits.file_bytes // 1024 // 1024} MB",
                "先汇总再画",
            ) from exc
        except Exception as exc:
            logger.warning("图表读数据文件 %s 失败", path, exc_info=True)
            raise _data_issue("data_file", f"读文件 {path} 失败", "稍后再试") from exc
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise _data_issue(
                "data_file", f"文件 {path} 不是 UTF-8 编码", "先用命令转成 UTF-8 的 CSV"
            ) from exc
        rows = CsvReader.read(text, path) if suffix == "csv" else JsonReader.read(text, path)
        if len(rows) > self.limits.file_rows:
            raise _limit_issue(
                "data_file",
                f"文件 {path} 有 {len(rows):,} 行，超过上限 {self.limits.file_rows:,} 行",
                "先汇总再画",
            )
        return rows

    def _shape(self, rows: list[Any], origin: dict[str, Any]) -> ChartData:
        """每行是「列名 → 值」，值只能是数字、文字或空；列不超过上限；单元格文字不超长。"""
        where = "data_file" if origin["kind"] == "file" else "data"
        if not rows:
            raise _data_issue(where, "数据是空的", "至少要有几行")
        names: dict[str, None] = {}
        for i, row in enumerate(rows, start=1):
            if not isinstance(row, Mapping):
                raise _data_issue(where, f"第 {i} 行不是对象", '每行写成 {"列名": 值, …}')
            for key, value in row.items():
                if isinstance(value, Mapping | list):
                    raise _data_issue(
                        where, f"第 {i} 行的 {key} 是嵌套的对象或数组", "单元格只能是数字、文字或空"
                    )
                if isinstance(value, str) and len(value) > self.limits.cell_chars:
                    raise _limit_issue(
                        where,
                        f"第 {i} 行的 {key} 有 {len(value)} 字，"
                        f"超过一个单元格的上限 {self.limits.cell_chars} 字",
                        "图上放不下这么长的文字，先缩短",
                    )
                names.setdefault(str(key), None)
        if len(names) > self.limits.columns:
            raise _limit_issue(
                where,
                f"数据有 {len(names)} 列，超过上限 {self.limits.columns} 列",
                "只留画图要用的几列",
            )
        clean = [{str(k): v for k, v in row.items()} for row in rows]
        columns, not_numbers = ColumnTypes.infer(list(names), clean)
        return ChartData(columns=columns, rows=clean, origin=origin, not_numbers=not_numbers)
