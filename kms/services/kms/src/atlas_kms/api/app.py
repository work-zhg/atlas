from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi import PREFIX, OpsGuard
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import APIRouter, FastAPI

from ..errors import CATALOG
from ..jobs import AuditPurgeJob, KeyRotationJob, VersionDestroyJob
from ..material import RootKeyring
from ..params import kms_config
from ..settings import KmsSettings, get_settings
from ..wiring import Kms
from . import crypto, keys, root
from .desk import CryptoDesk

__all__ = ["create_app"]


def create_app(
    *,
    settings: KmsSettings | None = None,
    keyring: RootKeyring | None = None,
    background: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    kms = Kms.build(settings, keyring=keyring)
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

    app = FastAPI(title="Atlas KMS", version="0.1.0", lifespan=lifespan)
    app.state.kms = kms
    app.state.crypto = CryptoDesk(kms)
    app.state.jobs = jobs
    drain.mount(app, detail=lambda: {"root": kms.keyring.current().root_id})

    app.include_router(crypto.router)
    guard = OpsGuard(settings.ops_api_key.get_secret_value() if settings.ops_api_key else None)
    app.state.ops_guard = guard
    ops = APIRouter(prefix=PREFIX)
    ops.include_router(keys.router)
    ops.include_router(root.router)
    ops.include_router(
        ConfigRoutes(config, guard, scope=ConfigScope.SYSTEM, prefix="/configs").router
    )
    app.include_router(ops)
    install(app, catalog=CATALOG)
    return app
