from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.app_caller import AppCaller
from ..access.principal import Principal
from ..access.resolver import CallerResolver
from ..db.models import App
from ..db.session import get_session
from ..kernel.audit import Actor
from ..settings import UCSettings, get_settings

__all__ = [
    "CallerDep",
    "CallingAppDep",
    "OpsDep",
    "Principal",
    "PrincipalDep",
    "ReadCallerDep",
    "SessionDep",
    "SettingsDep",
    "require",
]


SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
SettingsDep = Annotated[UCSettings, Depends(get_settings)]


def _resolver(session: SessionDep, settings: SettingsDep) -> CallerResolver:
    return CallerResolver(session, settings)


ResolverDep = Annotated[CallerResolver, Depends(_resolver)]


async def _person(request: Request, resolver: ResolverDep) -> Principal:
    return await resolver.person(request)


PrincipalDep = Annotated[Principal, Depends(_person)]


def require(*ops: str):
    async def _dep(principal: PrincipalDep) -> Principal:
        return CallerResolver.require(principal, *ops)

    return Depends(_dep)


async def _app(request: Request, resolver: ResolverDep) -> AppCaller:
    return await resolver.app(request)


async def _app_reading(request: Request, resolver: ResolverDep) -> AppCaller:
    return await resolver.app(request, read_only=True)


CallerDep = Annotated[AppCaller, Depends(_app)]
ReadCallerDep = Annotated[AppCaller, Depends(_app_reading)]


async def _calling_app(request: Request, resolver: ResolverDep) -> App:
    return await resolver.calling_app(request)


CallingAppDep = Annotated[App, Depends(_calling_app)]


async def _operator(request: Request, settings: SettingsDep, session: SessionDep) -> Actor:
    return await CallerResolver(session, settings).operator(request)


OpsDep = Annotated[Actor, Depends(_operator)]
