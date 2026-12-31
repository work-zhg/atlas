from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from atlas_base import SOURCE_LOCALE, Versions

from .contract import PLATFORM_VIEWS, TENANT_COLUMN, TENANT_VIEWS, names_someone

__all__ = [
    "Asker",
    "Checked",
    "ColumnType",
    "DataView",
    "Every",
    "Freshness",
    "Limits",
    "Meaning",
    "ResultColumn",
    "ViewColumn",
    "ViewKind",
    "ViewResult",
    "Wording",
    "spoken",
]

type Wording = Mapping[str, str]


def spoken(wording: Wording) -> str:
    if not wording:
        return ""
    others = {locale: said for locale, said in wording.items() if locale != SOURCE_LOCALE}
    return Versions(wording.get(SOURCE_LOCALE, ""), others)


class ViewKind(StrEnum):
    TENANT = "tenant"
    PLATFORM = "platform"

    @property
    def database(self) -> str:
        return TENANT_VIEWS if self is ViewKind.TENANT else PLATFORM_VIEWS


class Every(StrEnum):
    DAY = "day"
    MINUTES = "minutes"


class ColumnType(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    TIME = "time"


@dataclass(frozen=True)
class ViewColumn:
    name: str
    type: ColumnType
    title: Wording
    unit: Wording = field(default_factory=dict)


@dataclass(frozen=True)
class DataView:
    name: str
    kind: ViewKind
    title: Wording
    about: Wording
    every: Every
    date_column: str
    columns: tuple[ViewColumn, ...]

    def column(self, name: str) -> ViewColumn | None:
        wanted = name.lower()
        return next((c for c in self.columns if c.name.lower() == wanted), None)

    def fits(self, actual: frozenset[str]) -> bool:
        if not {c.name for c in self.columns} <= actual:
            return False
        if self.kind is ViewKind.TENANT:
            return TENANT_COLUMN in actual
        return not any(names_someone(c) for c in actual)

    def dump(self) -> str:
        body = {
            "title": dict(self.title),
            "about": dict(self.about),
            "every": self.every.value,
            "date_column": self.date_column,
            "columns": [
                {
                    "name": c.name,
                    "type": c.type.value,
                    "title": dict(c.title),
                    "unit": dict(c.unit),
                }
                for c in self.columns
            ],
        }
        return json.dumps(body, ensure_ascii=False)

    @classmethod
    def load(cls, name: str, kind: ViewKind, saved: str) -> Self:
        body: dict[str, Any] = json.loads(saved)
        return cls(
            name=name,
            kind=kind,
            title=body["title"],
            about=body["about"],
            every=Every(body["every"]),
            date_column=body["date_column"],
            columns=tuple(
                ViewColumn(c["name"], ColumnType(c["type"]), c["title"], c.get("unit") or {})
                for c in body["columns"]
            ),
        )


@dataclass(frozen=True)
class Freshness:
    until: datetime
    released_at: str
    reconciled: bool


@dataclass(frozen=True)
class Asker:
    tenant_uuid: UUID
    uid: str | None
    platform: bool

    def sees(self, view: DataView) -> bool:
        return self.platform or view.kind is ViewKind.TENANT


@dataclass(frozen=True)
class Limits:
    seconds: int
    rows: int


@dataclass(frozen=True)
class ResultColumn:
    name: str
    type: ColumnType
    title: str = ""
    unit: str = ""


@dataclass(frozen=True)
class Meaning:
    title: str = ""
    unit: str = ""
    field: str = ""


@dataclass(frozen=True)
class Checked:
    sent: str
    views: tuple[DataView, ...]
    columns: Mapping[str, Meaning]
    used: frozenset[str]
    until: datetime

    @property
    def rewritten(self) -> bool:
        return any(v.kind is ViewKind.TENANT for v in self.views)


@dataclass(frozen=True)
class ViewResult:
    query_uuid: UUID
    checked: Checked
    columns: Sequence[ResultColumn]
    rows: Sequence[tuple[Any, ...]]
    more: bool
    ms: int
