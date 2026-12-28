from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..jobs import AuditPurgeJob, KeyRotationJob, VersionDestroyJob
from ..material import RootKeyring
from ..params import kms_config
from ..settings import KmsSettings, get_settings
from ..wiring import Kms
from . import audit, crypto, keys, me, root
from .configs import config_router
from .desk import CryptoDesk

__all__ = ["create_app"]


def create_app(
    *,
    settings: KmsSettings | None = None,
    keyring: RootKeyring | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
    background: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    kms = Kms.build(settings, keyring=keyring, uc_transport=uc_transport)
    jobs = JobScheduler()
    drain = Drain()
    config = kms_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        if background:
            jobs.register(
                KeyRotationJob(kms), scope="instance", every=settings.rotate_interval_s, jitter=60
            )
            jobs.register(
                VersionDestroyJob(kms),
                scope="instance",
                every=settings.destroy_interval_s,
                jitter=60,
            )
            jobs.register(
                AuditPurgeJob(kms), scope="instance", every=settings.purge_interval_s, jitter=60
            )
            jobs.start()
            watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            if background:
                await jobs.stop()
            await kms.aclose()

    app = FastAPI(title="Atlas KMS", version="0.1.0", lifespan=lifespan)
    app.state.kms = kms
    app.state.crypto = CryptoDesk(kms)
    app.state.jobs = jobs
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app, detail=lambda: {"root": kms.keyring.current().root_id})

    for r in (crypto.router, me.router, keys.router, audit.router, root.router):
        app.include_router(r)
    app.include_router(config_router(config, kms.authz))
    install(app, catalog=CATALOG)
    return app
