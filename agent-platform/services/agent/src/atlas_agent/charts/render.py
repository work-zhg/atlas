from __future__ import annotations

import copy
import dataclasses
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .catalog import FIELD_KEYS, ChartCatalog, ChartKind, Expect
from .data import (
    ChartData,
    ChartDataLoader,
    DataSource,
    InlineRows,
    WorkspaceFile,
    WorkspaceReader,
    as_number,
)
from .issue import ChartIssue, IssueCategory

__all__ = [
    "SNAPSHOT_MAX_BYTES",
    "TITLE_MAX",
    "ChartRejected",
    "ChartRendered",
    "ChartRequest",
    "ChartService",
    "ChartSnapshot",
]

SNAPSHOT_MAX_BYTES = 256 * 1024
TITLE_MAX = 60

_ORDER = (
    IssueCategory.TYPE,
    IssueCategory.OPTION,
    IssueCategory.DATA,
    IssueCategory.LIMIT,
    IssueCategory.FIELD,
    IssueCategory.COLUMN,
)


@dataclass(frozen=True)
class ChartRequest:
    kind: Any
    title: Any = None
    data: Any = None
    data_file: Any = None
    fields: Mapping[str, Any] = field(default_factory=dict)
    children: Any = None
    options: Any = field(default_factory=dict)


@dataclass(frozen=True)
class ChartSnapshot:
    id: str
    kind: str
    title: str
    config: dict[str, Any]
    columns: list[dict[str, str]]
    rows: int
    bytes: int
    catalog_version: str
    origin: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "config": self.config,
            "columns": self.columns,
            "rows": self.rows,
            "bytes": self.bytes,
            "catalog_version": self.catalog_version,
            "origin": self.origin,
        }


@dataclass(frozen=True)
class ChartRendered:
    snapshot: ChartSnapshot
    receipt: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ChartRejected:
    issues: list[ChartIssue]
    receipt: str


class _Stop(Exception):
    def __init__(self, issues: list[ChartIssue]) -> None:
        super().__init__(issues[0].message if issues else "")
        self.issues = issues


class ChartChecks:
    def __init__(self, catalog: ChartCatalog) -> None:
        self.catalog = catalog

    def kind(self, request: ChartRequest) -> ChartKind:
        kind = self.catalog.kind(request.kind)
        if kind is None:
            names = "、".join(self.catalog.names())
            wrote = request.kind if isinstance(request.kind, str) and request.kind else "（没写）"
            raise _Stop(
                [
                    ChartIssue(
                        IssueCategory.TYPE,
                        "type",
                        f"不支持图表类型 {wrote}",
                        f"能用的有：{names}",
                    )
                ]
            )
        return kind

    def options(self, kind: ChartKind, request: ChartRequest) -> str:
        issues: list[ChartIssue] = []
        title = request.title
        if title is None:
            title = ""
        if not isinstance(title, str) or len(title) > TITLE_MAX:
            issues.append(
                ChartIssue(
                    IssueCategory.OPTION,
                    "title",
                    "title 的值不对",
                    f"要是不超过 {TITLE_MAX} 字的文字",
                )
            )
        options = request.options
        if not isinstance(options, Mapping):
            issues.append(
                ChartIssue(
                    IssueCategory.OPTION,
                    "options",
                    "options 要是对象",
                    '形如 {"axis": {"y": {"title": "万元"}}}',
                )
            )
        else:
            issues.extend(self.catalog.check(kind, options))
        slots = "、".join(s.key for s in kind.slots) + ("、children" if kind.dual else "")
        for key, value in request.fields.items():
            if kind.slot(key) is None:
                issues.append(
                    ChartIssue(
                        IssueCategory.OPTION,
                        key,
                        f"{kind.label}不用 {key}",
                        f"{kind.label}的字段是：{slots}",
                    )
                )
            elif not isinstance(value, str) or not value.strip():
                issues.append(ChartIssue(IssueCategory.OPTION, key, f"{key} 要写数据里的列名"))
        if kind.dual or request.children is not None:
            issues.extend(
                i
                for i in self.catalog.check_children(kind, request.children)
                if i.category is IssueCategory.OPTION
            )
        if issues:
            raise _Stop(issues)
        return title.strip() if isinstance(title, str) else ""

    def fields(self, kind: ChartKind, request: ChartRequest) -> None:
        issues = [
            ChartIssue(
                IssueCategory.FIELD,
                slot.key,
                f"{kind.label}要 {slot.key}（{slot.label}）",
                "写数据里的列名",
            )
            for slot in kind.slots
            if slot.required and slot.key not in request.fields
        ]
        if kind.dual:
            issues.extend(
                i
                for i in self.catalog.check_children(kind, request.children)
                if i.category is IssueCategory.FIELD
            )
        if issues:
            raise _Stop(issues)

    @staticmethod
    def first_category(issues: list[ChartIssue]) -> list[ChartIssue]:
        for category in _ORDER:
            hit = [i for i in issues if i.category is category]
            if hit:
                return hit
        return issues


class FieldBinding:
    @staticmethod
    def refs(kind: ChartKind, request: ChartRequest) -> list[tuple[str, str, Expect]]:
        refs: list[tuple[str, str, Expect]] = []
        for key, value in request.fields.items():
            slot = kind.slot(key)
            if slot is not None and isinstance(value, str):
                refs.append((key, value.strip(), slot.expects))
        options = request.options if isinstance(request.options, Mapping) else {}
        label = options.get("label")
        if isinstance(label, Mapping) and isinstance(label.get("text"), str):
            refs.append(("options.label.text", label["text"].strip(), Expect.ANY))
        if kind.dual and isinstance(request.children, list):
            for i, child in enumerate(request.children):
                if not isinstance(child, Mapping):
                    continue
                if isinstance(child.get("yField"), str):
                    refs.append((f"children[{i}].yField", child["yField"].strip(), Expect.NUMBER))
                if isinstance(child.get("colorField"), str):
                    refs.append(
                        (f"children[{i}].colorField", child["colorField"].strip(), Expect.ANY)
                    )
                child_label = child.get("label")
                if isinstance(child_label, Mapping) and isinstance(child_label.get("text"), str):
                    refs.append(
                        (f"children[{i}].label.text", child_label["text"].strip(), Expect.ANY)
                    )
        return refs

    @staticmethod
    def check(kind: ChartKind, request: ChartRequest, data: ChartData) -> None:
        issues: list[ChartIssue] = []
        have = "、".join(data.names())
        for path, column, expects in FieldBinding.refs(kind, request):
            col = data.column(column)
            if col is None:
                issues.append(
                    ChartIssue(
                        IssueCategory.COLUMN,
                        path,
                        f"{path} 是 {column}，但数据里没有这一列",
                        f"有 {have}",
                    )
                )
                continue
            if expects is Expect.NUMBER and col.type != "number":
                bad = data.not_numbers.get(column, [])
                if not bad:
                    issues.append(
                        ChartIssue(IssueCategory.COLUMN, path, f"{path} {column} 这一列全是空的")
                    )
                    continue
                shown = "、".join(str(n) for n in bad[:5]) + ("……" if len(bad) > 5 else "")
                issues.append(
                    ChartIssue(
                        IssueCategory.COLUMN,
                        path,
                        f"{path} {column} 要是数值，有 {len(bad)} 行不是数字（第 {shown} 行）",
                        "数值列只写数字：单位、百分号、千分位去掉，单位写进坐标轴标题",
                    )
                )
        if issues:
            raise _Stop(issues)


class SnapshotBudget:
    @staticmethod
    def check(size: int) -> None:
        if size > SNAPSHOT_MAX_BYTES:
            raise _Stop(
                [
                    ChartIssue(
                        IssueCategory.LIMIT,
                        "data",
                        f"整张图 {size / 1024:.0f} KB，超过上限 {SNAPSHOT_MAX_BYTES // 1024} KB",
                        "数据太多：先汇总再画，或只留画图要用的几列",
                    )
                ]
            )


class ChartService:
    def __init__(
        self, catalog: ChartCatalog | None = None, loader: ChartDataLoader | None = None
    ) -> None:
        self.catalog = catalog or ChartCatalog()
        self.checks = ChartChecks(self.catalog)
        self.loader = loader or ChartDataLoader()

    async def render(
        self, request: ChartRequest, files: WorkspaceReader | None
    ) -> ChartRendered | ChartRejected:
        try:
            kind = self.checks.kind(request)
            title = self.checks.options(kind, request)
            data = await self._load(request, files)
            self.checks.fields(kind, request)
            FieldBinding.check(kind, request, data)
            return self._snapshot(kind, title, request, data)
        except _Stop as stop:
            issues = ChartChecks.first_category(stop.issues)
            return ChartRejected(issues=issues, receipt=ChartReceipt.rejected(issues))

    async def _load(self, request: ChartRequest, files: WorkspaceReader | None) -> ChartData:
        given_rows = request.data is not None
        given_file = request.data_file is not None
        if given_rows and given_file:
            raise _Stop([ChartIssue(IssueCategory.DATA, "data", "data 和 data_file 只给一个")])
        if not given_rows and not given_file:
            hint = "用 data 直接给若干行" + (
                "，或用 data_file 给工作区里的文件路径" if files is not None else ""
            )
            raise _Stop([ChartIssue(IssueCategory.DATA, "data", "没给数据", hint)])
        source: DataSource = (
            InlineRows(request.data) if given_rows else WorkspaceFile(request.data_file)
        )
        loaded = await self.loader.load(source, files)
        if isinstance(loaded, ChartIssue):
            raise _Stop([loaded])
        return loaded

    def _snapshot(
        self, kind: ChartKind, title: str, request: ChartRequest, data: ChartData
    ) -> ChartRendered:
        numeric = {
            column
            for _, column, expects in FieldBinding.refs(kind, request)
            if expects is Expect.NUMBER
        }
        rows = [_with_numbers(row, numeric) for row in data.rows]
        fields = {
            key: str(request.fields[key]).strip() for key in FIELD_KEYS if key in request.fields
        }
        config: dict[str, Any] = {**fields, **copy.deepcopy(dict(request.options))}
        if kind.dual:
            config["children"] = copy.deepcopy(request.children)
        warnings = DefaultsPolicy.apply(kind, config, rows, fields)
        config["data"] = rows
        snapshot = ChartSnapshot(
            id=f"chart_{uuid.uuid4().hex[:12]}",
            kind=kind.name,
            title=title,
            config=config,
            columns=[{"name": c.name, "type": c.type} for c in data.columns],
            rows=len(rows),
            bytes=0,
            catalog_version=self.catalog.version,
            origin=data.origin,
        )
        size = len(json.dumps(snapshot.to_json(), ensure_ascii=False).encode())
        SnapshotBudget.check(size)
        snapshot = dataclasses.replace(snapshot, bytes=size)
        return ChartRendered(
            snapshot=snapshot,
            receipt=ChartReceipt.rendered(kind, snapshot, fields, rows, warnings),
            warnings=warnings,
        )


def _with_numbers(row: dict[str, Any], numeric: set[str]) -> dict[str, Any]:
    if not numeric:
        return dict(row)
    out = dict(row)
    for name in numeric:
        if name in out:
            out[name] = as_number(out[name])
    return out


class DefaultsPolicy:
    @staticmethod
    def apply(
        kind: ChartKind, config: dict[str, Any], rows: list[dict[str, Any]], fields: dict[str, str]
    ) -> list[str]:
        defaults = kind.defaults
        warnings: list[str] = []
        x = fields.get("xField")
        if defaults.slider_after is not None and x is not None:
            points = len({_hashable(row.get(x)) for row in rows})
            if points > defaults.slider_after:
                config.setdefault("slider", {"x": {}})
        color = fields.get("colorField")
        if defaults.warn_categories is not None and color is not None:
            categories = len({_hashable(row.get(color)) for row in rows})
            if categories > defaults.warn_categories:
                warnings.append(
                    f"{kind.label}有 {categories} 个分类，超过 {defaults.warn_categories} "
                    "个看不清："
                    "下次把小的合并成「其他」再画"
                )
        if defaults.label_value and "label" not in config and "yField" in fields:
            config["label"] = {"text": fields["yField"]}
        for key, value in defaults.config.items():
            config.setdefault(key, copy.deepcopy(value))
        if kind.dual and isinstance(config.get("children"), list) and len(config["children"]) == 2:
            second = config["children"][1]
            axis = second.setdefault("axis", {})
            if isinstance(axis, dict):
                y = axis.setdefault("y", {})
                if isinstance(y, dict):
                    y.setdefault("position", "right")
        return warnings


def _hashable(value: Any) -> Any:
    return value if isinstance(value, str | int | float | bool | None) else str(value)


class ChartReceipt:
    @staticmethod
    def rendered(
        kind: ChartKind,
        snapshot: ChartSnapshot,
        fields: dict[str, str],
        rows: list[dict[str, Any]],
        warnings: list[str],
    ) -> str:
        name = f"{kind.label}《{snapshot.title}》" if snapshot.title else kind.label
        parts = [f"{snapshot.rows} 行数据"]
        color = fields.get("colorField")
        if color is not None and kind.name not in ("Pie", "Heatmap"):
            parts.append(f"{len({_hashable(r.get(color)) for r in rows})} 个分组")
        origin = snapshot.origin
        source = f"（数据来自 {origin['path']}）" if origin.get("kind") == "file" else ""
        text = (
            f"已在对话里展示{name}：{'，'.join(parts)}{source}。"
            "用户已经看到图，回答里不用再逐条列数据，直接说结论。"
        )
        if warnings:
            text += "提醒：" + "；".join(warnings) + "。"
        return text

    @staticmethod
    def rejected(issues: list[ChartIssue]) -> str:
        lines = [f"- {issue.text()}" for issue in issues]
        return "图没画成，用户没有看到图：\n" + "\n".join(lines) + "\n改好后重新调用。"
