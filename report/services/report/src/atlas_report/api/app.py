from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_dataviews.routes import ViewRoutes
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..ops import ReportTenantLifecycle
from ..params import Params
from ..settings import ReportSettings, get_settings
from ..wiring import Outside, Report
from . import connections, dashboards, datasets, me, outline, query

__all__ = ["create_app"]

PRESETS_EVERY_S = 300


def create_app(
    *,
    settings: ReportSettings | None = None,
    outside: Outside | None = None,
    params: Params | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    rp = Report.build(settings, outside=outside, params=params)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await rp.config.register()
        live = ServiceParams(settings, rp.config)
        await live.start()
        if rp.metrics.connected:
            rp.jobs.register(rp.preset_job(), scope="instance", every=PRESETS_EVERY_S, jitter=5)
        rp.jobs.start()
        watch_jobs(rp.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await rp.aclose()

    app = FastAPI(title="Atlas Report", version="0.1.0", lifespan=lifespan)
    app.state.report = rp
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    for module in (me, connections, datasets, dashboards, query, outline):
        app.include_router(module.router)
    app.include_router(ViewRoutes(rp.views, me.ViewReaders(rp), rp.metrics.names).router)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(
        app,
        OpsGuard(key),
        ReportTenantLifecycle(rp.sessions),
        config=rp.config,
        jobs=rp.jobs,
    )
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
