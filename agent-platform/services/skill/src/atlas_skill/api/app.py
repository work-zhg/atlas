from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..access.control import AccessControl
from ..access.usercenter import UserCenterGateway
from ..errors import CATALOG
from ..params import skill_config
from ..settings import get_settings
from . import admin, internal
from .ops import mount_ops

__all__ = ["create_app"]


def create_app(
    *,
    storage: Any = None,
    uc: UserCenterGateway | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    settings = get_settings()
    drain = Drain()
    owned = uc is None
    gateway = uc or UserCenterGateway(
        settings.uc_base_url, app_code=settings.uc_app_code, snapshot_ttl_s=settings.authz_ttl_s
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        config = skill_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            if owned:
                await gateway.aclose()

    app = FastAPI(title="Atlas Skill", version="0.1.0", lifespan=lifespan)
    app.state.access = AccessControl(gateway)
    if storage is not None:
        app.state.storage = storage
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    app.include_router(internal.router)
    app.include_router(admin.router)
    mount_ops(app)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
