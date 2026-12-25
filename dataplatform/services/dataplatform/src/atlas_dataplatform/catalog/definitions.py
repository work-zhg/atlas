from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any

import yaml
from atlas_dataexport import split_comment

from ..warehouse import Span
from .model import Column, Layer

__all__ = ["TopicDef", "Topics", "TotalRule", "TransformFile", "load_topics", "parse"]

TOPICS_DIR = Path(__file__).resolve().parent.parent / "topics"

_FILE = re.compile(r"^\s*/\*(?P<head>.*?)\*/(?P<sql>.*)$", re.S)
SNAPSHOT_THIN_AFTER_DAYS = 90


@dataclass(frozen=True)
class TotalRule:
    column: str
    upstream: str
    upstream_column: str | None


@dataclass(frozen=True)
class TransformFile:
    code: str
    layer: Layer
    topic: str | None
    title: str
    description: str
    published: bool
    span: Span
    date_column: str
    primary_key: tuple[str, ...]
    columns: tuple[Column, ...]
    totals: tuple[TotalRule, ...]
    retention_months: int | None
    thin_after_days: int | None
    sql: str

    @property
    def sql_hash(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class TopicDef:
    code: str
    title: str
    deadline: time


@dataclass(frozen=True)
class Topics:
    topics: tuple[TopicDef, ...]
    files: tuple[TransformFile, ...]


def _column(line: str) -> Column:
    parts = [p.strip() for p in line.split("|")]
    if len(parts) != 3:
        raise ValueError(f"列要写成「名字 | 类型 | 说明」：{line}")
    title, unit = split_comment(parts[2])
    return Column(parts[0], parts[1].replace(" ", ""), title, unit)


def _total(column: str, rule: dict[str, str]) -> TotalRule:
    return TotalRule(column, rule["table"], rule.get("column"))


def parse(code: str, text: str, *, topic: str | None) -> TransformFile:
    m = _FILE.match(text)
    if m is None:
        raise ValueError(f"{code}：开头要有一段块注释，写表的说明")
    head: dict[str, Any] = yaml.safe_load(m["head"]) or {}
    known = {
        "title", "description", "layer", "publish", "whole_table_by", "primary_key", "columns",
        "totals", "retention_months", "snapshot",
    }  # fmt: skip
    unknown = set(head) - known
    if unknown:
        raise ValueError(f"{code}：不认识的说明 {sorted(unknown)}")
    columns = tuple(_column(c) for c in head["columns"])
    names = [c.name for c in columns]
    key = tuple(head["primary_key"])
    if len(set(names)) != len(names) or not set(key) <= set(names):
        raise ValueError(f"{code}：列重复，或主键不在列里")
    whole = head.get("whole_table_by")
    date_column = whole or "biz_date"
    if date_column not in names:
        raise ValueError(f"{code}：没有分块用的列 {date_column}")
    return TransformFile(
        code=code,
        layer=Layer(head["layer"]),
        topic=topic,
        title=head["title"],
        description=head["description"],
        published=bool(head.get("publish", False)),
        span=Span.WHOLE if whole else Span.DAILY,
        date_column=date_column,
        primary_key=key,
        columns=columns,
        totals=tuple(_total(c, r) for c, r in (head.get("totals") or {}).items()),
        retention_months=head.get("retention_months"),
        thin_after_days=SNAPSHOT_THIN_AFTER_DAYS if head.get("snapshot") else None,
        sql=m["sql"].strip().rstrip(";").strip(),
    )


def load_topics(root: Path = TOPICS_DIR) -> Topics:
    topics: list[TopicDef] = []
    files: list[TransformFile] = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        meta = folder / "topic.yaml"
        topic: str | None = None
        if meta.is_file():
            info = yaml.safe_load(meta.read_text("utf-8"))
            topic = folder.name
            topics.append(TopicDef(topic, info["title"], time.fromisoformat(info["deadline"])))
        files += [
            parse(f.stem, f.read_text("utf-8"), topic=topic) for f in sorted(folder.glob("*.sql"))
        ]
    _unique(f.code for f in files)
    return Topics(tuple(topics), tuple(files))


def _unique(codes: Iterable[str]) -> None:
    seen: set[str] = set()
    for code in codes:
        if code in seen:
            raise ValueError(f"两个加工文件产出同一张表：{code}")
        seen.add(code)
