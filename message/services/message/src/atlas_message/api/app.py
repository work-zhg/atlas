from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..ops import MessageTenantLifecycle
from ..settings import MessageSettings, get_settings
from ..wiring import Message
from . import accounts, bots, matches, messages, records

__all__ = ["create_app"]


def create_app(
    *, settings: MessageSettings | None = None, message: Message | None = None
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    ms = message or Message(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await ms.config.register()
        live = ServiceParams(settings, ms.config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await ms.aclose()

    app = FastAPI(title="Atlas Message", version="0.1.0", lifespan=lifespan)
    app.state.message = ms
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    drain.mount(app)
    for module in (accounts, bots, matches, messages, records):
        app.include_router(module.router)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(app, OpsGuard(key), MessageTenantLifecycle(ms.sessions), config=ms.config)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
