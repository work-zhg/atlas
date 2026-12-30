from __future__ import annotations

from datetime import date
from typing import Annotated, TypedDict

from fastapi import Depends, Request

from ...business.access import Member
from ...business.catalog import Catalog, Metric, spoken
from ...business.figures import figure

__all__ = ["PREFIX", "CategoryOut", "MemberDep", "category_of", "day_text", "figure_of"]

PREFIX = "/v1"


async def _member(request: Request) -> Member:
    return await request.app.state.business.access.member(request.headers)


MemberDep = Annotated[Member, Depends(_member)]


class CategoryOut(TypedDict):
    key: str
    title: str
    manage: bool


def category_of(who: Member, catalog: Catalog, key: str) -> CategoryOut:
    return {"key": key, "title": catalog.category_title(key), "manage": key in who.manages}


def day_text(day: date | None) -> str | None:
    return day.isoformat() if day else None


def figure_of(metric: Metric, value: float | None) -> str | None:
    return None if value is None else figure(value, spoken(metric.unit), metric.digits)
