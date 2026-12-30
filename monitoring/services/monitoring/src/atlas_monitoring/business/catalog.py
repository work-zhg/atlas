from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Self
from zoneinfo import ZoneInfo

from atlas_base import SOURCE_LOCALE, Versions, known_timezone
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..db.session import Sessions
from .model import Catalogue

__all__ = [
    "Breakdown",
    "Catalog",
    "CatalogBook",
    "Found",
    "Gap",
    "Metric",
    "Table",
    "Wording",
    "spoken",
]


def _in_source_language(value: dict[str, str]) -> dict[str, str]:
    if not value.get(SOURCE_LOCALE):
        raise ValueError(f"缺少 {SOURCE_LOCALE}")
    return value


Wording = Annotated[dict[str, str], AfterValidator(_in_source_language)]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,30}$")]
Ident = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]


def spoken(wording: Mapping[str, str]) -> Versions:
    others = {locale: said for locale, said in wording.items() if locale != SOURCE_LOCALE}
    return Versions(wording[SOURCE_LOCALE], others)


class _Part(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Category(_Part):
    key: Key
    title: Wording


class Gap(_Part):
    """数是 0、但其实发生过的对象：说清楚为什么是 0，去哪里补。"""

    dimension: Key
    happened: Annotated[list[Ident], Field(min_length=1)]
    note: Wording
    link_text: Wording
    link: Annotated[str, StringConstraints(pattern=r"^/[^/\\]\S*$")]


class Metric(_Part):
    """一个可以盯的数 =（add 的合计 − subtract 的合计）÷ per 的合计 × times。"""

    key: Key
    category: Key
    title: Wording
    unit: Wording
    digits: Annotated[int, Field(ge=0, le=6)] = 0
    add: Annotated[list[Ident], Field(min_length=1)]
    subtract: list[Ident] = []
    per: list[Ident] = []
    times: Annotated[Decimal, Field(gt=0)] = Decimal(1)
    gap: Gap | None = None

    @property
    def columns(self) -> set[str]:
        return {*self.add, *self.subtract, *self.per}

    def measure(self, sums: Mapping[str, Decimal]) -> float | None:
        def total(columns: Sequence[str]) -> Decimal:
            return sum((sums.get(c, Decimal(0)) for c in columns), Decimal(0))

        value = total(self.add) - total(self.subtract)
        if self.per:
            base = total(self.per)
            if not base:
                return None
            value /= base
        step = Decimal(1).scaleb(-self.digits)
        return float((value * self.times).quantize(step, ROUND_HALF_UP))


class Breakdown(_Part):
    key: Key
    title: Wording
    id: Ident
    name: Ident


class Table(_Part):
    table: Ident
    date: Ident = "biz_date"
    deadline: time
    metrics: Annotated[list[Metric], Field(min_length=1)]
    dimensions: list[Breakdown] = []

    def dimension(self, key: str) -> Breakdown | None:
        return next((d for d in self.dimensions if d.key == key), None)


@dataclass(frozen=True)
class Found:
    table: Table
    metric: Metric


class Catalog(_Part):
    timezone: Annotated[str, AfterValidator(known_timezone)]
    categories: list[Category]
    tables: list[Table]

    @model_validator(mode="after")
    def _connected(self) -> Self:
        categories = {c.key for c in self.categories}
        metrics = [m for t in self.tables for m in t.metrics]
        repeated = [k for k, n in Counter(m.key for m in metrics).items() if n > 1]
        if repeated:
            raise ValueError(f"指标编码重复：{sorted(repeated)}")
        unknown = {m.category for m in metrics} - categories
        if unknown:
            raise ValueError(f"没有登记的类别：{sorted(unknown)}")
        for table in self.tables:
            lost = {m.gap.dimension for m in table.metrics if m.gap} - {
                d.key for d in table.dimensions
            }
            if lost:
                raise ValueError(f"没有登记的分组：{sorted(lost)}")
        return self

    @classmethod
    def empty(cls) -> Catalog:
        return cls(timezone="Asia/Shanghai", categories=[], tables=[])

    @property
    def names(self) -> frozenset[str]:
        return frozenset(t.table for t in self.tables)

    def find(self, metric: str) -> Found | None:
        return next((Found(t, m) for t in self.tables for m in t.metrics if m.key == metric), None)

    def category_title(self, key: str) -> str:
        return next((spoken(c.title) for c in self.categories if c.key == key), key)

    def expected(self, tables: Collection[str], now: datetime) -> date | None:
        wanted = [t for t in self.tables if t.table in tables]
        if not wanted:
            return None
        local = now.astimezone(ZoneInfo(self.timezone))
        late = max(t.deadline for t in wanted)
        return local.date() - timedelta(days=1 if local.time() >= late else 2)


class CatalogBook:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def save(self, provider: str, catalog: Catalog) -> None:
        content: dict[str, Any] = catalog.model_dump(mode="json")
        async with self._sessions() as s, s.begin():
            stmt = insert(Catalogue).values(provider=provider, content=content)
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Catalogue.provider], set_={"content": content}
                )
            )

    async def of(self, provider: str) -> Catalog:
        async with self._sessions() as s:
            content = await s.scalar(
                select(Catalogue.content).where(Catalogue.provider == provider)
            )
        return Catalog.model_validate(content) if content else Catalog.empty()
