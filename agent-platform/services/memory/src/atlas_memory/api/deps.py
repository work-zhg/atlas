"""接口依赖：会话、各领域的服务、实例访问。

ReadGrant / WriteGrant / OwnerGrant 是每个实例接口的入口：按路径里的作用域编码 + 关联主键找到
实例；作用域打开了数据权限开关时，按请求头里的调用用户在用户中心校验级别（§3.7）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.control import AccessControl, Grant
from ..access.identity import Caller
from ..access.permissions import DataPermissions, Level
from ..content.repository import ContentRepository
from ..content.service import ContentService
from ..db.session import get_session
from ..instance.registry import InstanceRegistry
from ..revision.log import RevisionLog
from ..revision.service import RevisionService
from ..settings import MemorySettings, get_settings

__all__ = [
    "AccessDep",
    "ContentDep",
    "OwnerGrant",
    "ReadGrant",
    "RegistryDep",
    "RevisionDep",
    "WriteGrant",
]

#: scope="function"：请求事务在响应发出之前提交（不然调用方拿到 200 时库里可能还没写）
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def get_perms(request: Request) -> DataPermissions:
    """进程内单例（app 生命周期里建好；测试注入内存实现）。"""
    return request.app.state.perms  # type: ignore[no-any-return]


def get_registry(session: SessionDep) -> InstanceRegistry:
    return InstanceRegistry(session)


RegistryDep = Annotated[InstanceRegistry, Depends(get_registry)]


def get_access(
    registry: RegistryDep, perms: Annotated[DataPermissions, Depends(get_perms)]
) -> AccessControl:
    return AccessControl(registry, perms)


def get_content(
    session: SessionDep, settings: Annotated[MemorySettings, Depends(get_settings)]
) -> ContentService:
    return ContentService(
        ContentRepository(session),
        RevisionLog(session),
        entry_max_chars=settings.entry_max_chars,
        max_removes=settings.write_max_removes,
    )


def get_revisions(session: SessionDep, registry: RegistryDep) -> RevisionService:
    return RevisionService(RevisionLog(session), ContentRepository(session), registry)


AccessDep = Annotated[AccessControl, Depends(get_access)]
ContentDep = Annotated[ContentService, Depends(get_content)]
RevisionDep = Annotated[RevisionService, Depends(get_revisions)]


def _grant(need: Level) -> Callable[..., Awaitable[Grant]]:
    async def dep(scope: str, key: str, request: Request, access: AccessDep) -> Grant:
        return await access.open(scope, key, Caller.from_headers(request.headers), need)

    return dep


ReadGrant = Annotated[Grant, Depends(_grant(Level.READ))]
WriteGrant = Annotated[Grant, Depends(_grant(Level.WRITE))]
OwnerGrant = Annotated[Grant, Depends(_grant(Level.OWNER))]
