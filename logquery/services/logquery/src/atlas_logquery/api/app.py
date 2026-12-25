from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from atlas_jobs import JobRoutes, JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi import PREFIX, OpsGuard
from atlas_opsapi.job_board import DatabaseJobBoard
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import APIRouter, FastAPI

from ..db.session import Sessions, get_sessionmaker
from ..errors import CATALOG
from ..params import CONFIG_KEYS
from ..records import QueryRecords, RecordCleanup
from ..search import LogSearch, LogStore
from ..settings import LogQuerySettings, get_settings
from .logs import LogRoutes

__all__ = ["create_app"]

CLEANUP_EVERY_S = 6 * 3600


def create_app(
    *,
    settings: LogQuerySettings | None = None,
    sessions: Sessions | None = None,
    store: LogStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    sessions = sessions or get_sessionmaker()
    store = store or LogStore(settings.logs_url, timeout_s=settings.query_timeout_s)
    records = QueryRecords(sessions)
    config, jobs, drain = AppConfig(sessions, CONFIG_KEYS), JobScheduler(), Drain()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        jobs.register(
            RecordCleanup(records, lambda: settings.record_keep_days),
            scope="instance",
            every=CLEANUP_EVERY_S,
            jitter=600,
        )
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await jobs.stop()
            await store.aclose()

    app = FastAPI(title="Atlas Log Query", version="0.1.0", lifespan=lifespan)
    drain.mount(app)

    guard = OpsGuard(settings.ops_api_key.get_secret_value() if settings.ops_api_key else None)
    ops = APIRouter(prefix=PREFIX, tags=["ops"])
    ops.include_router(
        ConfigRoutes(config, guard, scope=ConfigScope.SYSTEM, prefix="/configs").router
    )
    app.state.ops_guard = guard
    jobs.share(DatabaseJobBoard(sessions))
    ops.include_router(JobRoutes(jobs, guard, prefix="/jobs").router)
    ops.include_router(LogRoutes(LogSearch(store, settings), records).router)
    app.include_router(ops)

    install(app, catalog=CATALOG)
    return app
