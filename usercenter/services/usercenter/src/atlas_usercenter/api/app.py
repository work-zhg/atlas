from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..db.session import get_sessionmaker
from ..errors import CATALOG
from ..gitaccounts import SYNC_EVERY_S, GitAccountFollower, GitAccountJob, GitAccountSync
from ..params import uc_config
from ..settings import get_settings
from . import apps, auth, open, ops, org, perm, users

__all__ = ["create_app"]

logger = logging.getLogger("atlas_usercenter")


def create_app(*, cors_origins: list[str] | None = None) -> FastAPI:
    drain = Drain()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        config = uc_config()
        await config.register()
        live = ServiceParams(get_settings(), config)
        await live.start()
        jobs = JobScheduler()
        sync = GitAccountSync(get_sessionmaker(), get_settings())
        jobs.register(GitAccountJob(sync), scope="instance", every=SYNC_EVERY_S, jitter=1.0)
        jobs.start()
        watch_jobs(jobs)
        follower = GitAccountFollower(sync)
        follower.start()
        try:
            async with drain.running():
                yield
        finally:
            await follower.stop()
            await jobs.stop()
            await live.stop()

    app = FastAPI(title="Atlas User Center", version="0.1.0", lifespan=lifespan)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    for r in (
        auth.router,
        org.router,
        users.router,
        apps.router,
        perm.router,
        open.router,
        ops.router,
    ):
        app.include_router(r)
    app.include_router(
        ConfigRoutes(
            uc_config(),
            OpsGuard(get_settings().ops_api_key),
            scope=ConfigScope.SYSTEM,
            prefix="/ops/v1/configs",
        ).router
    )
    install(app, catalog=CATALOG)
    return app
