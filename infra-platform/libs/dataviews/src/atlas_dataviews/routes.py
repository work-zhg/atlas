from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from typing import Annotated, Protocol, TypedDict

from atlas_base import iso
from atlas_ucclient import LevelName
from fastapi import APIRouter, Query, Request

from .cells import Cell, cell_of
from .desk import SeenView, ViewDesk
from .model import Asker, ColumnType, Every, ViewKind, spoken

__all__ = ["MetricSource", "MetricsOut", "ViewGuard", "ViewRoutes", "metrics_like"]

METRICS_SHOWN = 50

type MetricSource = Callable[[], Awaitable[Mapping[str, tuple[str, str]]]]


class ViewGuard(Protocol):
    async def asker(self, request: Request) -> Asker: ...

    async def platform(self, request: Request) -> None: ...


class ViewColumnOut(TypedDict):
    name: str
    type: ColumnType
    title: str
    unit: str


class ViewOut(TypedDict):
    """readable 为 false 是没有数据权限：看得到名称和字段，不能预览、不能用；owners 是找谁授权。

    level 是 OWNER 的能给别人授权。
    """

    name: str
    title: str
    about: str
    kind: ViewKind
    every: Every
    date_column: str
    readable: bool
    level: LevelName
    owners: list[str]
    data_until: str | None
    late: bool
    columns: list[ViewColumnOut]


class ViewsOut(TypedDict):
    data: list[ViewOut]
    total: int


class ViewRowsOut(TypedDict):
    """最多 100 行，more 是还有没列出来的。"""

    columns: list[str]
    data: list[list[Cell]]
    more: bool
    ms: int


class CompanyOut(TypedDict):
    tenant_uuid: str
    name: str


class CompaniesOut(TypedDict):
    data: list[CompanyOut]


class MetricOut(TypedDict):
    name: str
    type: str
    help: str


class MetricsOut(TypedDict):
    data: list[MetricOut]
    total: int


class ViewRoutes:
    def __init__(
        self, desk: ViewDesk, guard: ViewGuard, metrics: MetricSource, *, prefix: str = "/v1"
    ) -> None:
        self._desk = desk
        self._guard = guard
        self._metrics = metrics
        self.router = APIRouter(prefix=prefix, tags=["数据视图"])
        add = self.router.add_api_route
        add("/views", self.list, methods=["GET"])
        add("/views/{name}", self.get, methods=["GET"])
        add("/views/{name}/rows", self.rows, methods=["GET"])
        add("/views/{name}/companies", self.companies, methods=["GET"])
        add("/metrics", self.metrics, methods=["GET"])

    async def list(self, request: Request) -> ViewsOut:
        """不分页：视图随版本发布，一共十几张。没有权限的也列，平台视图只列给平台配置角色。"""
        found = [_view(v) for v in await self._desk.all(await self._guard.asker(request))]
        return {"data": found, "total": len(found)}

    async def get(self, request: Request, name: str) -> ViewOut:
        return _view(await self._desk.get(await self._guard.asker(request), name))

    async def rows(
        self,
        request: Request,
        name: str,
        day: date | None = None,
        company: Annotated[str, Query(max_length=64)] = "",
    ) -> ViewRowsOut:
        """预览数据，只看得到本企业的行；company 只有平台视图能写。"""
        found = await self._desk.rows(await self._guard.asker(request), name, day, company)
        return {
            "columns": [c.name for c in found.columns],
            "data": [
                [cell_of(v, c.type) for v, c in zip(r, found.columns, strict=True)]
                for r in found.rows
            ],
            "more": found.more,
            "ms": found.ms,
        }

    async def companies(self, request: Request, name: str) -> CompaniesOut:
        """平台视图里最近两周有数的企业，最多 200 家。"""
        found = await self._desk.companies(await self._guard.asker(request), name)
        return {"data": [{"tenant_uuid": uuid, "name": shown} for uuid, shown in found]}

    async def metrics(
        self, request: Request, q: Annotated[str, Query(max_length=100)] = ""
    ) -> MetricsOut:
        """按名称、说明搜监控指标，最多 50 个。只有平台配置角色能用。"""
        await self._guard.platform(request)
        return metrics_like(await self._metrics(), q)


def metrics_like(known: Mapping[str, tuple[str, str]], q: str) -> MetricsOut:
    words = q.casefold().split()
    found = [
        (name, kind, about)
        for name, (kind, about) in sorted(known.items())
        if all(w in f"{name} {about}".casefold() for w in words)
    ]
    return {
        "data": [
            {"name": n, "type": kind, "help": about} for n, kind, about in found[:METRICS_SHOWN]
        ],
        "total": len(found),
    }


def _view(seen: SeenView) -> ViewOut:
    view = seen.view
    return {
        "name": view.name,
        "title": spoken(view.title),
        "about": spoken(view.about),
        "kind": view.kind,
        "every": view.every,
        "date_column": view.date_column,
        "readable": seen.readable,
        "level": seen.level.code,
        "owners": seen.owners,
        "data_until": iso(seen.fresh.until) if seen.fresh else None,
        "late": bool(seen.fresh and seen.fresh.late),
        "columns": [
            {"name": c.name, "type": c.type, "title": spoken(c.title), "unit": spoken(c.unit)}
            for c in view.columns
        ],
    }
