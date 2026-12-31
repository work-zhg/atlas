from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_dataviews.routes import ViewRoutes
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI

from ..errors import CATALOG
from ..ops import MonitoringTenantLifecycle
from ..settings import MonitoringSettings, get_settings
from ..wiring import Monitoring
from .alerts import AlertRoutes
from .channels import ChannelRoutes
from .hooks import AlertHook
from .me import MeRoutes, ViewReaders
from .outline import OutlineRoutes
from .rules import RuleRoutes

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
    app.state.monitoring = m
    OpsRoutes.mount(app, guard, MonitoringTenantLifecycle(m.sessions), config=m.config, jobs=m.jobs)
    app.include_router(AlertHook(m.intake, settings.alert_token).router)
    app.include_router(ViewRoutes(m.views, ViewReaders(m), m.prometheus.metrics).router)
    for routes in (MeRoutes, RuleRoutes, AlertRoutes, ChannelRoutes, OutlineRoutes):
        app.include_router(routes(m).router)

    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
