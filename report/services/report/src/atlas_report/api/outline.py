from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ..access import Caller
from ..errors import Forbidden
from ..i18n import t
from ..outline.boards import DashboardOutlines
from ..outline.search import OutlineSearch
from ..outline.shapes import (
    ChartTrialIn,
    DashboardEdit,
    DashboardNew,
    DashboardOutlineOut,
    DashboardPublishedOut,
    DashboardSavedOut,
    DatasetOutlineOut,
    FoundOut,
    Given,
    SampleOut,
)
from .deps import CallerDep, ReportDep, SessionDep

router = APIRouter(prefix="/v1/outlines", tags=["看板（按名称）"])


async def _person(request: Request, c: CallerDep) -> Caller:
    acting = (request.headers.get("x-auth-uid") or "").strip()
    if acting and acting != c.operator_uid:
        raise Forbidden("PEOPLE_ONLY", t("outline.peopleOnly"))
    return c


PersonDep = Annotated[Caller, Depends(_person)]


async def _outlines(c: PersonDep, rp: ReportDep, session: SessionDep) -> DashboardOutlines:
    return DashboardOutlines(rp, session, c)


async def _search(c: PersonDep, rp: ReportDep, session: SessionDep) -> OutlineSearch:
    return OutlineSearch(rp, session, c)


OutlinesDep = Annotated[DashboardOutlines, Depends(_outlines)]
SearchDep = Annotated[OutlineSearch, Depends(_search)]
Ref = Annotated[str, Field(min_length=1, max_length=300)]
RefQuery = Annotated[str, Query(min_length=1, max_length=300)]
Words = Annotated[str, Query(max_length=200)]


class DashboardEditIn(DashboardEdit):
    dashboard: Ref
    rev: Annotated[int, Field(ge=1)]
    change_published: bool = False


class DashboardReleaseIn(Given):
    dashboard: Ref
    rev: Annotated[int, Field(ge=1)]


@router.get("/search")
async def search(found: SearchDep, q: Words = "") -> FoundOut:
    """按关键词找我能看的看板和能用的数据集；几个词要同时出现。"""
    return await found.search(q)


@router.get("/dataset")
async def dataset(
    found: SearchDep, dataset: RefQuery, field: Words = "", q: Words = ""
) -> DatasetOutlineOut:
    """一个数据集能画什么、数据到哪天；写了 field，再列出那个维度里有哪几个。"""
    return await found.dataset(dataset, field, q)


@router.post("/trial")
async def trial(outlines: OutlinesDep, body: ChartTrialIn) -> SampleOut:
    """不保存，照这样取一次数，最多给 100 行。"""
    return await outlines.trial(body)


@router.get("/dashboard")
async def read(
    outlines: OutlinesDep, dashboard: RefQuery, data: bool = False
) -> DashboardOutlineOut:
    """读一个看板，dashboard 是名称或页面的链接；data 为 true 时每张图都取一次数。"""
    return await outlines.read(dashboard, data=data)


@router.post("/dashboards")
async def create(outlines: OutlinesDep, body: DashboardNew) -> DashboardSavedOut:
    """新建看板，存成草稿，只有自己能看。同样的看板刚才已经建好了，返回那一个。"""
    return await outlines.create(body)


@router.patch("/dashboard")
async def update(outlines: OutlinesDep, body: DashboardEditIn) -> DashboardSavedOut:
    """改看板，只写要改的。rev 和现在的不一样就不保存；已发布的要写 change_published。"""
    return await outlines.update(
        body.dashboard, body.rev, body, change_published=body.change_published
    )


@router.post("/dashboard/publish")
async def publish(outlines: OutlinesDep, body: DashboardReleaseIn) -> DashboardPublishedOut:
    """发布草稿。只发布 rev 那一版；不能发布时写明原因。"""
    return await outlines.publish(body.dashboard, body.rev)
