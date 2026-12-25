from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

from atlas_base import background, current_context
from atlas_servicekit import ServiceIdentity, setup_logging
from atlas_tenancy import tenant_log_fields
from celery import Celery, Task
from celery.signals import (
    before_task_publish,
    worker_process_init,
    worker_process_shutdown,
)
from celery.signals import setup_logging as celery_setup_logging

from ..settings import get_settings
from .broker import broker_url

__all__ = ["BULK_QUEUE", "DEFAULT_QUEUE", "celery_app", "get_runtime", "run_async"]

logger = logging.getLogger(__name__)

DEFAULT_QUEUE = "dataset"
BULK_QUEUE = "dataset_bulk"

_CAUSED_BY = "caused_by"


class _TracedTask(Task):
    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        with background(f"task:{self.name}", caused_by=self.request.get(_CAUSED_BY) or ""):
            return super().__call__(*args, **kwargs)


_settings = get_settings()
celery_app = Celery(
    "atlas_knowledge",
    broker=broker_url(_settings),
    task_cls=_TracedTask,
)
celery_app.conf.update(
    task_default_queue=DEFAULT_QUEUE,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_transport_options={"visibility_timeout": 7 * 24 * 3600},
    broker_connection_retry_on_startup=True,
    imports=("atlas_knowledge.tasks.indexing",),
    worker_redirect_stdouts=False,
)

_loop: asyncio.AbstractEventLoop | None = None
_runtime: Any = None
_live: Any = None


def _ensure_loop() -> asyncio.AbstractEventLoop:
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


def run_async[T](coro: Coroutine[Any, Any, T]) -> T:
    loop = _ensure_loop()
    loop.run_until_complete(_refresh_params())
    return loop.run_until_complete(coro)


async def _refresh_params() -> None:
    global _live
    try:
        if _live is None:
            from atlas_appconfig import AppConfig
            from atlas_servicekit import ServiceParams

            from ..db.session import get_sessionmaker
            from ..params import CONFIG_KEYS

            live = ServiceParams(
                get_settings(), AppConfig(get_sessionmaker(), CONFIG_KEYS), poll_s=0
            )
            await live.start()
            _live = live
        else:
            await _live.refresh()
    except Exception:
        logger.warning("读系统参数失败，先沿用现在的值", exc_info=True)


def get_runtime() -> Any:
    global _runtime
    if _runtime is None:
        from ..runtime import build_runtime

        _runtime = build_runtime(get_settings())
    return _runtime


@celery_setup_logging.connect
def _keep_logging(**_: Any) -> None: ...


@before_task_publish.connect
def _mark_origin(headers: dict[str, Any] | None = None, **_: Any) -> None:
    here = current_context()
    if headers is not None and here is not None:
        headers[_CAUSED_BY] = here.caused_by or here.request_id


@worker_process_init.connect
def _init_process(**_: Any) -> None:
    from atlas_appconfig import preload

    from ..telemetry import setup_telemetry

    setup_logging(
        ServiceIdentity.here("knowledge", "worker"), get_settings(), fields=tenant_log_fields
    )
    _ensure_loop()
    preload(get_settings(), get_settings().database_dsn())
    setup_telemetry(get_settings(), service_name=f"{get_settings().otel_service_name}-worker")


@worker_process_shutdown.connect
def _shutdown_process(**_: Any) -> None:
    from ..telemetry import shutdown_telemetry

    global _runtime
    shutdown_telemetry()
    if _runtime is not None and _loop is not None and not _loop.is_closed():
        try:
            _loop.run_until_complete(_runtime.aclose())
        except Exception:
            logger.warning("关闭 worker 资源失败", exc_info=True)
    _runtime = None
