from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_kmsclient import KmsClient
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..params import coderepo_config
from ..settings import CodeRepoSettings, get_settings
from ..wiring import CodeRepo
from . import admin, hooks, internal, repos
from .ops import mount_ops

__all__ = ["create_app"]


def create_app(
    *,
    settings: CodeRepoSettings | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
    host_transport: httpx.AsyncBaseTransport | None = None,
    push_transport: httpx.AsyncBaseTransport | None = None,
    kms: KmsClient | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    cr = CodeRepo.build(
        settings,
        uc_transport=uc_transport,
        host_transport=host_transport,
        push_transport=push_transport,
        kms=kms,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        config = coderepo_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await cr.aclose()

    app = FastAPI(title="Atlas CodeRepo", version="0.1.0", lifespan=lifespan)
    app.state.coderepo = cr
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    app.include_router(admin.router)
    app.include_router(internal.router)
    app.include_router(repos.router)
    app.include_router(hooks.router)
    mount_ops(app)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
