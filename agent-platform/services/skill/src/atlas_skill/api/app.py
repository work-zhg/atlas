from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..access.control import AccessControl
from ..access.usercenter import UserCenterGateway
from ..check.reviewer import ModelPort, ModelReviewer
from ..check.service import SafetyCheck
from ..db.session import get_sessionmaker
from ..drafts.runner import SWEEP_EVERY_S, CheckRunner, DraftCheckJob
from ..errors import CATALOG
from ..params import skill_config
from ..providers.model_platform import CheckModel
from ..settings import get_settings
from . import admin, drafts, internal
from .deps import app_storage
from .ops import mount_ops

__all__ = ["create_app"]


def create_app(
    *,
    storage: Any = None,
    uc: UserCenterGateway | None = None,
    model: ModelPort | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    settings = get_settings()
    jobs = JobScheduler()
    drain = Drain()
    owned = uc is None
    checker = CheckModel.of(settings)
    gateway = uc or UserCenterGateway(
        settings.uc_base_url, app_code=settings.uc_app_code, snapshot_ttl_s=settings.authz_ttl_s
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = skill_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        jobs.register(
            DraftCheckJob(app.state.check_runner),
            scope="instance",
            every=SWEEP_EVERY_S,
            jitter=SWEEP_EVERY_S / 4,
        )
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await jobs.stop()
            await app.state.check_runner.aclose()
            await live.stop()
            await checker.aclose()
            if owned:
                await gateway.aclose()

    app = FastAPI(title="Atlas Skill", version="0.1.0", lifespan=lifespan)
    app.state.access = AccessControl(gateway)
    app.state.check_runner = CheckRunner(
        get_sessionmaker(),
        lambda: app_storage(app, settings),
        SafetyCheck(ModelReviewer(model or checker)),
    )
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
    app.include_router(drafts.router)
    mount_ops(app, jobs)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app
