from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI

from ..errors import CATALOG
from ..ops import DataTenantLifecycle
from ..settings import PlatformSettings, get_settings
from ..wiring import DataPlatform
from .pipeline import PipelineRoutes

__all__ = ["create_app"]


def create_app(
    *, settings: PlatformSettings | None = None, platform: DataPlatform | None = None
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    dp = platform or DataPlatform.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await dp.config.register()
        live = ServiceParams(settings, dp.config)
        await live.start()
        await dp.prepare()
        dp.register_service_jobs()
        dp.jobs.start()
        watch_jobs(dp.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await dp.aclose()

    app = FastAPI(title="Atlas Data Platform", version="0.1.0", lifespan=lifespan)
    app.state.platform = dp

    drain.mount(app)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    guard = OpsGuard(key)
    ops = OpsRoutes(
        guard,
        DataTenantLifecycle(dp.sessions, dp.views, dp.retired),
        config=dp.config,
        jobs=dp.jobs,
    )
    ops.router.include_router(PipelineRoutes(dp, ops.dependency()).router)
    app.include_router(ops.router)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
