from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..ops import WikiTenantLifecycle
from ..settings import WikiSettings, get_settings
from ..wiring import Wiki
from . import adoption, changes, conversations, files, internal, members, projects, search

__all__ = ["create_app"]


def create_app(*, settings: WikiSettings | None = None, wiki: Wiki | None = None) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    wk = wiki or Wiki.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await wk.config.register()
        live = ServiceParams(settings, wk.config)
        await live.start()
        wk.register_jobs()
        wk.jobs.start()
        watch_jobs(wk.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await wk.aclose()

    app = FastAPI(title="Atlas Wiki", version="0.1.0", lifespan=lifespan)
    app.state.wiki = wk
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    drain.mount(app)
    for module in (projects, adoption, files, changes, conversations, members, search, internal):
        app.include_router(module.router)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(
        app,
        OpsGuard(key),
        WikiTenantLifecycle(wk.sessions, wk.store),
        config=wk.config,
        jobs=wk.jobs,
    )
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
