from __future__ import annotations

import logging

from ..db.session import get_sessionmaker
from ..document.runner import IngestionPipeline
from .celery_app import celery_app, get_runtime, run_async

__all__ = ["indexing_task", "rebuild_index_task"]

logger = logging.getLogger(__name__)


@celery_app.task(name="kb.indexing", queue="dataset")
def indexing_task(document_uuid: str | list[str]) -> None:
    if isinstance(document_uuid, list):
        for one in document_uuid:
            indexing_task.delay(one)
        return
    run_async(IngestionPipeline(get_runtime(), get_sessionmaker()).run_queued(document_uuid))


@celery_app.task(name="kb.rebuild_index", queue="dataset")
def rebuild_index_task(version_uuid: str) -> None:
    from ..index.rebuild import Rebuilder

    run_async(Rebuilder(get_runtime(), get_sessionmaker()).run_queued(version_uuid))
