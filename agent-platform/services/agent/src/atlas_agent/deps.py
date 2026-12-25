from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_notices import Notices
from atlas_redis import RedisClient
from fastapi import Depends, Request

from .approval import ApprovalService
from .db.session import SessionDep
from .domain.run_executor import RunExecutor
from .identity import current_user
from .redisx import get_redis_component, shared_notices, shared_redis
from .services.agent import AgentService
from .services.catalog import CatalogService
from .services.meta import EditorOptions
from .services.run import RunService
from .services.thread import ThreadService
from .services.thread_files import ThreadFiles
from .services.thread_stream import ThreadStream
from .settings import Settings, get_settings
from .stream.relay import EventRelay

SettingsDep = Annotated[Settings, Depends(get_settings)]
CurrentUserDep = Annotated[UUID, Depends(current_user)]


def get_redis() -> RedisClient:
    return shared_redis()


RedisDep = Annotated[RedisClient, Depends(get_redis)]


def get_notices() -> Notices:
    return shared_notices()


NoticesDep = Annotated[Notices, Depends(get_notices)]


async def get_editor_options(
    session: SessionDep, redis: RedisDep, settings: SettingsDep
) -> EditorOptions:
    return EditorOptions(session, redis, settings)


EditorOptionsDep = Annotated[EditorOptions, Depends(get_editor_options)]


def get_executor(request: Request) -> RunExecutor:
    return request.app.state.executor


ExecutorDep = Annotated[RunExecutor, Depends(get_executor)]


async def get_approval_service(
    session: SessionDep, executor: ExecutorDep, notices: NoticesDep
) -> ApprovalService:
    return ApprovalService(session, listener=executor, notices=notices)


ApprovalServiceDep = Annotated[ApprovalService, Depends(get_approval_service)]


async def get_run_service(
    session: SessionDep,
    settings: SettingsDep,
    executor: ExecutorDep,
) -> RunService:
    redis = get_redis_component()
    return RunService(session, redis.events, settings, executor)


RunServiceDep = Annotated[RunService, Depends(get_run_service)]


async def get_thread_stream(
    request: Request, session: SessionDep, settings: SettingsDep
) -> ThreadStream:
    streams = get_redis_component().event_streams
    relay = EventRelay(streams, ttl_s=settings.run_events_ttl_s)
    return ThreadStream(session, relay, settings, request.app.state.stream_gate)


ThreadStreamDep = Annotated[ThreadStream, Depends(get_thread_stream)]


async def get_thread_files(session: SessionDep, settings: SettingsDep) -> ThreadFiles:
    return ThreadFiles(session, settings)


ThreadFilesDep = Annotated[ThreadFiles, Depends(get_thread_files)]


def _uc(request: Request):
    return request.app.state.uc


async def get_agent_service(
    request: Request, session: SessionDep, settings: SettingsDep, redis: RedisDep
) -> AgentService:
    service = AgentService(session, settings, redis, uc=_uc(request))
    service.subscribe(await get_thread_service(request, session, settings))
    return service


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
