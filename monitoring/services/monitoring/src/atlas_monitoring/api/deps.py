from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query, Request

from ..access import Member
from ..sight import Sight

__all__ = ["PREFIX", "AnyoneDep", "Limit", "MemberDep", "Offset", "Search", "SightDep"]

PREFIX = "/v1"

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Search = Annotated[str, Query(max_length=60)]


async def _member(request: Request) -> Member:
    return await request.app.state.monitoring.access.member(request.headers)


async def _configurer(who: Annotated[Member, Depends(_member)]) -> Member:
    who.must_configure()
    return who


AnyoneDep = Annotated[Member, Depends(_member)]
MemberDep = Annotated[Member, Depends(_configurer)]


async def _sight(request: Request, who: MemberDep) -> Sight:
    return await request.app.state.monitoring.sights.of(who)


SightDep = Annotated[Sight, Depends(_sight)]
