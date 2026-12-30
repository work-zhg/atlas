from __future__ import annotations

from datetime import date
from typing import Annotated, TypedDict

from fastapi import APIRouter, Query

from ...business import Business
from ...business.catalog import Catalog, Found, spoken
from ...business.freshness import DataState
from ...business.model import Source
from ...business.numbers import Numbers
from ...errors import Invalid
from ...i18n import t
from ..deps import Search
from .deps import PREFIX, CategoryOut, MemberDep, category_of, day_text

__all__ = ["CatalogRoutes"]


class DimensionOut(TypedDict):
    key: str
    title: str


class MetricOut(TypedDict):
    key: str
    category: str
    title: str
    unit: str
    digits: int
    dimensions: list[DimensionOut]


class LimitsOut(TypedDict):
    rules: int
    max_rules: int
    max_objects: int
    max_channels: int


class DataOut(TypedDict):
    """数据截至哪天；late 是到点了还没有更新的那一天。"""

    until: str | None
    late: str | None


class MeOut(TypedDict):
    name: str
    ready: bool
    categories: list[CategoryOut]
    channels: bool


class CatalogOut(TypedDict):
    metrics: list[MetricOut]
    limits: LimitsOut
    notify_hours: str
    data: DataOut


class OptionOut(TypedDict):
    key: str
    name: str


class OptionsOut(TypedDict):
    data: list[OptionOut]


class CatalogRoutes:
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix=PREFIX, tags=["业务告警"])
        add = self.router.add_api_route
        add("/me", self.me, methods=["GET"])
        add("/catalog", self.catalog, methods=["GET"])
        add("/options", self.options, methods=["GET"])

    async def me(self, who: MemberDep) -> MeOut:
        """我能看、能管哪几类；一类都没有、也不能管渠道的，就是没有访问权限。

        ready=false 是本企业还没有接上分析库。
        """
        source = await self._b.sources.find()
        catalog = await self._catalog(source)
        titles = [c.key for c in catalog.categories]
        shown = [*titles, *sorted(who.sees - {*titles})] if source is None else titles
        return {
            "name": who.name,
            "ready": source is not None,
            "categories": [category_of(who, catalog, key) for key in shown if key in who.sees],
            "channels": who.channels,
        }

    async def _catalog(self, source: Source | None) -> Catalog:
        return await self._b.catalogs.of(source.provider) if source else Catalog.empty()

    async def catalog(self, who: MemberDep) -> CatalogOut:
        """能选的指标（只有看得到的类别）、各种上限、数据截至哪天。"""
        settings = self._b.settings
        source = await self._b.sources.require()
        catalog = await self._catalog(source)
        return {
            "metrics": [
                _metric(Found(table, metric))
                for table in catalog.tables
                for metric in table.metrics
                if metric.category in who.sees
            ],
            "limits": {
                "rules": await self._b.rules.count(),
                "max_rules": settings.biz_max_rules,
                "max_objects": settings.biz_max_objects,
                "max_channels": settings.biz_max_channels,
            },
            "notify_hours": settings.notify_hours,
            "data": self._data(source, catalog),
        }

    def _data(self, source: Source, catalog: Catalog) -> DataOut:
        state = DataState.of(source.data_dates, catalog, self._b.clock())
        return {"until": day_text(state.until), "late": day_text(state.late)}

    async def options(
        self,
        who: MemberDep,
        metric: Annotated[str, Query(max_length=40)],
        dimension: Annotated[str, Query(max_length=40)],
        q: Search = "",
    ) -> OptionsOut:
        """筛选时能选的对象，最近两个月有过数的，最多 50 个，其余的按名字搜索。"""
        source = await self._b.sources.require()
        catalog = await self._catalog(source)
        found = catalog.find(metric)
        by = found.table.dimension(dimension) if found else None
        if found is None or by is None:
            raise Invalid("RULE_INVALID", t("business.metricGone"), problems=[])
        who.must_see(found.metric.category)
        async with self._b.readings.open(source) as db:
            numbers = Numbers(db, catalog)
            day: date | None = await numbers.day(found.table)
            rows = await numbers.choices(found.table, by, day, q.strip()) if day else []
        return {"data": [{"key": p.key, "name": p.name} for p in rows]}


def _metric(found: Found) -> MetricOut:
    metric = found.metric
    return {
        "key": metric.key,
        "category": metric.category,
        "title": spoken(metric.title),
        "unit": spoken(metric.unit),
        "digits": metric.digits,
        "dimensions": [{"key": d.key, "title": spoken(d.title)} for d in found.table.dimensions],
    }
