from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_opsapi import PREFIX, OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import APIRouter, FastAPI

from ..errors import CATALOG
from ..ops import MonitoringTenantLifecycle
from ..settings import MonitoringSettings, get_settings
from ..wiring import Monitoring
from . import business
from .alerts import AlertRoutes
from .channels import ChannelRoutes
from .configs import ConfigureRoutes
from .hooks import AlertHook

__all__ = ["create_app"]


def create_app(
    *, settings: MonitoringSettings | None = None, monitoring: Monitoring | None = None
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    m = monitoring or Monitoring.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await m.config.register()
        live = ServiceParams(settings, m.config)
        await live.start()
        await m.channels.ensure_fixed()
        m.export()
        m.register_jobs()
        m.jobs.start()
        watch_jobs(m.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            m.withdraw()
            await m.aclose()

    app = FastAPI(title="Atlas Monitoring", version="0.1.0", lifespan=lifespan)
    drain.mount(app)

    guard = OpsGuard(settings.ops_api_key.get_secret_value() if settings.ops_api_key else None)
    app.state.ops_guard = guard
    app.state.business = m.business
    OpsRoutes.mount(app, guard, MonitoringTenantLifecycle(m.sessions), config=m.config, jobs=m.jobs)
    ops = APIRouter(prefix=PREFIX, tags=["ops"])
    ops.include_router(ConfigureRoutes(m).router)
    ops.include_router(AlertRoutes(m).router)
    ops.include_router(ChannelRoutes(m).router)
    ops.include_router(business.UsageRoutes(m.business).router)
    app.include_router(ops)
    app.include_router(AlertHook(m.alerts, settings.alert_token).router)
    app.include_router(business.ProvidedRoutes(m.business).router)
    for routes in (
        business.CatalogRoutes,
        business.RuleRoutes,
        business.AlertRoutes,
        business.ChannelRoutes,
        business.OutlineRoutes,
    ):
        app.include_router(routes(m.business).router)

    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
