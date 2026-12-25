from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation, TenantScope
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from qdrant_client.http.exceptions import ResponseHandlingException

from ..access.auth import IdentityHeadersMiddleware
from ..document.storage import StorageNotConfigured
from ..errors import CATALOG
from ..jobs import EnhanceCacheCleanup, IngestSweep, RetrievalLogCleanup
from ..runtime import Runtime, build_runtime
from ..settings import get_settings
from ..telemetry import setup_telemetry, shutdown_telemetry, trace_requests
from . import datasets, search, sets
from .ops import mount_ops

__all__ = ["create_app"]

logger = logging.getLogger(__name__)


def create_app(*, runtime: Runtime | None = None, cors_origins: list[str] | None = None) -> FastAPI:
    jobs = JobScheduler()
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with TenantScope.isolated():
            async with _lifespan(app):
                yield

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = runtime is None
        app.state.runtime = runtime or build_runtime(get_settings())
        app.state.runtime.capacity = app.state.capacity
        await app.state.capacity.config.register()
        live = ServiceParams(app.state.runtime.settings, app.state.capacity.config)
        await live.start()
        if owned:
            setup_telemetry(app.state.runtime.settings)
        interval = app.state.runtime.settings.ingest_sweep_interval_s
        if interval > 0:
            jobs.register(IngestSweep(app.state.runtime), scope="instance", every=interval)
            jobs.register(EnhanceCacheCleanup(), scope="instance", every=24 * 3600)
            jobs.register(
                RetrievalLogCleanup(app.state.capacity.config), scope="instance", every=24 * 3600
            )
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await jobs.stop()
            await live.stop()
            if owned:
                await app.state.runtime.aclose()
                shutdown_telemetry()

    app = FastAPI(title="Atlas Knowledge", version="0.1.0", lifespan=lifespan)
    app.state.jobs = jobs
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    trace_requests(app)
    app.add_middleware(IdentityHeadersMiddleware)

    drain.mount(app)

    app.include_router(datasets.router)
    app.include_router(search.router)
    app.include_router(sets.router)
    mount_ops(app, jobs)
    install(app, catalog=CATALOG, unavailable=(ResponseHandlingException, StorageNotConfigured))
    app.add_middleware(TenantIsolation)
    return app
