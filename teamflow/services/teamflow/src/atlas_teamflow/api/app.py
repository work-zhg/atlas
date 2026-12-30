from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from atlas_jobs import JobRoutes, JobScheduler
from atlas_lifecycle import Drain
from atlas_notices import Notices
from atlas_redis import RedisConfig, RedisRuntime
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation, TenantScope
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from ..access import AccessControl, MarketLevel, PeopleDirectory, Principal
from ..agentplatform import AgentPlatform
from ..collab.atlas import AtlasSessions
from ..collab.dispatcher import InstructionDispatcher
from ..db.session import get_sessionmaker
from ..errors import CATALOG, Forbidden
from ..i18n import t
from ..inbox.channels import NotifyChannel
from ..inbox.notifier import Notifier
from ..jobs import DispatchSweep, Notify, SyncAgents
from ..outbound import IdentityScopeMiddleware
from ..params import teamflow_config
from ..settings import TFSettings, get_settings
from ..teams.agents import AgentDirectory
from ..teams.sync import AgentSync
from ..usercenter import UserCenter
from . import flow, mgmt, node_chat, outline
from .deps import AccessDep, build_services, current_principal
from .ops import mount_ops

__all__ = ["create_app"]

log = logging.getLogger("atlas_teamflow")


def create_app(
    settings: TFSettings | None = None,
    *,
    uc: UserCenter | None = None,
    atlas: AgentPlatform | None = None,
    notices: Notices | None = None,
    channels: dict[str, NotifyChannel] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    uc_client = uc or UserCenter(settings.uc_base_url)
    atlas_client = atlas or AgentPlatform(settings.atlas_base_url)
    redis: RedisRuntime | None = None
    if notices is None:
        if settings.redis_url:
            redis = RedisRuntime(
                RedisConfig(url=settings.redis_url, service="teamflow", login=settings.redis_login)
            )
            notices = Notices(redis.notices)
        else:
            notices = Notices.local()
    access = AccessControl(uc_client, ttl_seconds=settings.authz_ttl_seconds)
    access.cache.follow(notices)
    dispatcher = InstructionDispatcher(
        get_sessionmaker,
        AtlasSessions(atlas_client),
        lambda s: build_services(s, uc_client, atlas_client, notices).process,
    )
    if settings.embedded_worker:
        dispatcher.follow(notices)
    notifier = Notifier(get_sessionmaker, channels)
    jobs = JobScheduler()
    drain = Drain()
    if settings.embedded_worker:
        jobs.register(
            DispatchSweep(dispatcher), scope="instance", every=settings.dispatch_sweep_seconds
        )
    jobs.register(Notify(notifier), scope="instance", every=settings.notify_seconds)
    agent_sync = AgentSync(get_sessionmaker, AgentDirectory(atlas_client))
    jobs.register(SyncAgents(agent_sync), scope="instance", every=settings.agent_sync_seconds)
    watch_jobs(jobs)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = teamflow_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        with TenantScope.isolated():
            notices.start()
            jobs.start()
        async with drain.running():
            yield
        await live.stop()
        await jobs.stop()
        await dispatcher.drain()
        await notices.stop()
        if redis is not None:
            await redis.aclose()
        if uc is None:
            await uc_client.aclose()
        if atlas is None:
            await atlas_client.aclose()

    app = FastAPI(title="AI TeamFlow", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.uc = uc_client
    app.state.atlas = atlas_client
    app.state.notices = notices
    app.state.access = access
    app.state.people = PeopleDirectory(uc_client)
    app.state.dispatcher = dispatcher
    app.state.notifier = notifier
    app.state.agent_sync = agent_sync
    app.state.jobs = jobs
    app.state.drain = drain
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.add_middleware(IdentityScopeMiddleware)

    drain.mount(app)

    for r in (mgmt.router, flow.router, outline.router, node_chat.router):
        app.include_router(r)
    _mount_jobs(app, jobs)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    mount_ops(app, key, jobs)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app


class _OpsStaff:
    async def view(self, request: Request) -> str:
        return str(request.state.job_viewer)


async def _job_viewer(
    request: Request, access: AccessDep, p: Principal = Depends(current_principal)
) -> None:
    if access.market_level(p) is not MarketLevel.MAINTAIN:
        raise Forbidden("PERMISSION_DENIED", t("access.jobsOnly"))
    request.state.job_viewer = p.uid


def _mount_jobs(app: FastAPI, jobs: JobScheduler) -> None:
    routes: Any = JobRoutes(jobs, _OpsStaff(), prefix="/api/v1/jobs")
    app.include_router(routes.router, dependencies=[Depends(_job_viewer)])
