from __future__ import annotations

from typing import Annotated
from uuid import UUID

import redis.asyncio as aioredis
from atlas_notices import Notices
from fastapi import Depends, Request

from .approval import ApprovalService
from .config import Settings, get_settings
from .db.session import SessionDep
from .executor.base import RunExecutor
from .identity import current_user
from .redisx import get_redis_component, shared_notices, shared_redis
from .services.agent import AgentService
from .services.catalog import CatalogService
from .services.meta import MetaService
from .services.run import RunService
from .services.thread import ThreadService

SettingsDep = Annotated[Settings, Depends(get_settings)]
# SessionDep 定义在 db.session（函数作用域，见那里的说明），身份依赖也用它：同一请求只有一个 session
# 唯一的身份来源（§5.2）—— service 层不允许另取
CurrentUserDep = Annotated[UUID, Depends(current_user)]


def get_redis() -> aioredis.Redis:
    """共享的短命令客户端（redisx.RedisComponent）。★ 不关：连接池归组件，进程退出时统一关。"""
    return shared_redis()


RedisDep = Annotated[aioredis.Redis, Depends(get_redis)]


def get_notices() -> Notices:
    """跨副本通知（notices.py 登记了哪几种），进程级。"""
    return shared_notices()


NoticesDep = Annotated[Notices, Depends(get_notices)]


async def get_meta_service(
    session: SessionDep, redis: RedisDep, settings: SettingsDep
) -> MetaService:
    return MetaService(session, redis, settings)


MetaServiceDep = Annotated[MetaService, Depends(get_meta_service)]


def get_executor(request: Request) -> RunExecutor:
    """执行器是**进程级单例**（持有在跑的 task），挂在 app.state 上。

    换成 arq worker 时只改这一处（§12.1）。
    """
    return request.app.state.executor  # type: ignore[no-any-return]


ExecutorDep = Annotated[RunExecutor, Depends(get_executor)]


async def get_approval_service(
    session: SessionDep, executor: ExecutorDep, notices: NoticesDep
) -> ApprovalService:
    """审批组件：做了决定通知 Run 执行器（它实现 DecisionListener），并发通知叫醒在线等待的
    （CLI 的权限请求，可能在别的副本上），由这里接上。

    ★ 接线放在依赖注入里、不放在路由里：路由只认审批，审批只认 DecisionListener 接口，
      谁来续跑由组合根决定（c4-model/agent/code-approval.html）。
    """
    return ApprovalService(session, listener=executor, notices=notices)


ApprovalServiceDep = Annotated[ApprovalService, Depends(get_approval_service)]


async def get_run_service(
    session: SessionDep,
    redis: RedisDep,
    settings: SettingsDep,
    executor: ExecutorDep,
) -> RunService:
    # 事件流的阻塞读走单独的池（RedisComponent.streams），挂着的流再多也占不光短命令的连接
    return RunService(session, redis, settings, executor, streams=get_redis_component().streams)


RunServiceDep = Annotated[RunService, Depends(get_run_service)]


def _uc(request: Request):  # type: ignore[no-untyped-def]
    """进程级用户中心客户端（create_app 里建）。"""
    return request.app.state.uc


async def get_agent_service(
    request: Request, session: SessionDep, settings: SettingsDep, redis: RedisDep
) -> AgentService:
    return AgentService(session, settings, redis, uc=_uc(request))


async def get_thread_service(
    request: Request, session: SessionDep, settings: SettingsDep
) -> ThreadService:
    return ThreadService(
        session, settings, uc=_uc(request), memory=getattr(request.app.state, "memory", None)
    )


AgentServiceDep = Annotated[AgentService, Depends(get_agent_service)]
ThreadServiceDep = Annotated[ThreadService, Depends(get_thread_service)]


async def get_catalog_service(
    session: SessionDep, settings: SettingsDep, redis: RedisDep
) -> CatalogService:
    return CatalogService(session, settings, redis)


CatalogServiceDep = Annotated[CatalogService, Depends(get_catalog_service)]
