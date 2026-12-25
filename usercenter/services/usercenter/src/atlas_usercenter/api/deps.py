"""FastAPI 依赖：数据库会话、配置，和「是谁在调用」（access/）。"""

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


# ★ scope="function"：请求事务在响应发出之前提交。默认（request）是响应发出之后才执行 yield
#   后面的 commit —— 客户端拿到 200 立刻发下一个请求，会查不到刚写的数据（登录后立即调接口报
#   「登录已过期」）
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
SettingsDep = Annotated[UCSettings, Depends(get_settings)]


def _resolver(session: SessionDep, settings: SettingsDep) -> CallerResolver:
    return CallerResolver(session, settings)


ResolverDep = Annotated[CallerResolver, Depends(_resolver)]


async def _person(request: Request, resolver: ResolverDep) -> Principal:
    return await resolver.person(request)


PrincipalDep = Annotated[Principal, Depends(_person)]


def require(*ops: str):
    """要有这些操作码才能调的接口。"""

    async def _dep(principal: PrincipalDep) -> Principal:
        return CallerResolver.require(principal, *ops)

    return Depends(_dep)


async def _app(request: Request, resolver: ResolverDep) -> AppCaller:
    return await resolver.app(request)


async def _app_reading(request: Request, resolver: ResolverDep) -> AppCaller:
    return await resolver.app(request, read_only=True)


#: 开放接口。企业停用、到期时一律 403
CallerDep = Annotated[AppCaller, Depends(_app)]
#: 只读的权限查询用这个：企业停用、到期时照常回答，结果是「无权限」（caller.blocked）
ReadCallerDep = Annotated[AppCaller, Depends(_app_reading)]


async def _calling_app(request: Request, resolver: ResolverDep) -> App:
    return await resolver.calling_app(request)


#: 只认应用、不要租户：问「有哪些租户」时用
CallingAppDep = Annotated[App, Depends(_calling_app)]


async def _operator(request: Request, settings: SettingsDep, session: SessionDep) -> Actor:
    return await CallerResolver(session, settings).operator(request)


OpsDep = Annotated[Actor, Depends(_operator)]
