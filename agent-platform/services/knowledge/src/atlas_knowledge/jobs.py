from __future__ import annotations

from atlas_appconfig import AppConfig
from atlas_jobs import Job, JobContext, NoParams

from .db.session import get_sessionmaker
from .document.runner import StallSweeper
from .i18n import t
from .index.rebuild import Rebuilder
from .retrieval import retention
from .runtime import Runtime
from .segment.enhance_cache import cleanup

__all__ = ["EnhanceCacheCleanup", "IngestSweep", "RetrievalLogCleanup"]


class IngestSweep(Job):
    type = "knowledge.ingest_sweep"
    description = t("job.sweep")

    def __init__(self, runtime: Runtime) -> None:
        self._rt = runtime

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await StallSweeper(self._rt, get_sessionmaker()).recover()
        await Rebuilder(self._rt, get_sessionmaker()).recover()


class EnhanceCacheCleanup(Job):
    type = "knowledge.enhance_cache_cleanup"
    description = t("job.cacheCleanup")

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await cleanup(get_sessionmaker())


class RetrievalLogCleanup(Job):
    type = "knowledge.retrieval_log_cleanup"
    description = t("job.logCleanup")

    def __init__(self, config: AppConfig) -> None:
        self._config = config

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        days = await self._config.get(retention.RETRIEVAL_LOG_DAYS)
        await retention.cleanup(get_sessionmaker(), days)
