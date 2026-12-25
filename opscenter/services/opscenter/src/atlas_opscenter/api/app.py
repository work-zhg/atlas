from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi.guard import OpsGuard
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..access import AuthzSnapshotClient, CatalogSync, ModuleCatalog, PrincipalResolver
from ..db.session import get_sessionmaker
from ..errors import CATALOG
from ..gateway import OpsClient, SystemRegistry
from ..params import ops_config, params_engine
from ..settings import OpsSettings, get_settings
from ..signup import SignupCounterSweep
from ..systems import SELF, system_registry
from ..tenants import OperationSweeper, StepRunner
from . import audit, me, setup, signup, systems, tenants

__all__ = ["create_app"]


def create_app(
    *,
    settings: OpsSettings | None = None,
    registry: SystemRegistry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    background: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    registry = registry or system_registry(settings)
    client = OpsClient(registry, settings, transport=transport)
    modules = ModuleCatalog(registry)
    uc = registry.user_center
    uc_open = AuthzSnapshotClient(
        lambda: uc.base_url, timeout=settings.call_timeout_s, transport=transport
    )
    jobs = JobScheduler()
    drain = Drain()
    params = params_engine(settings)
    config = ops_config(params)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        live: ServiceParams | None = None
        if background:
            await config.register()
            live = ServiceParams(settings, config)
            await live.start()
            sessions = get_sessionmaker()
            jobs.register(
                OperationSweeper(sessions, StepRunner(client), settings.lease_s),
                scope="instance",
                every=settings.sweep_interval_s,
            )
            jobs.register(
                SignupCounterSweep(sessions), scope="instance", every=settings.signup_sweep_s
            )
            jobs.register(
                CatalogSync(client, modules, settings.home_url),
                scope="instance",
                every=settings.catalog_sync_s,
            )
            jobs.start()
            watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            if background:
                await jobs.stop()
            if live is not None:
                await live.stop()
            await client.aclose()
            await uc_open.aclose()
            await params.dispose()

    app = FastAPI(title="Atlas Ops Center", version="0.1.0", lifespan=lifespan)
    app.state.ops_client = client
    app.state.modules = modules
    app.state.resolver = PrincipalResolver(uc_open, modules, settings.authz_cache_s)
    app.state.catalog_sync = CatalogSync(client, modules, settings.home_url)
    app.state.jobs = jobs
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    for r in (
        me.router,
        audit.router,
        tenants.router,
        setup.SetupRoutes,
        systems.router,
        signup.router,
        signup.public,
    ):
        app.include_router(r)
    app.include_router(
        ConfigRoutes(
            config,
            OpsGuard(settings.system_keys.get(SELF)),
            scope=ConfigScope.SYSTEM,
            prefix="/ops/v1/configs",
        ).router
    )
    install(app, catalog=CATALOG)
    return app
