"""Celery 应用（与 Dify 的 worker 同构：Redis 作 broker，按队列分工）。

    队列 dataset        入库、重试（一次传几篇的）
    队列 dataset_bulk   大批量导入（一次超过 settings.ingest_bulk_threshold 篇）、重建索引
    队列 enrich         问答对 / 摘要（P2）
    队列 sync           网页 / Git 同步（P2）

★ dataset 和 dataset_bulk 由同一组 worker 消费，轮流取（kombu Redis 的默认顺序策略
  round_robin）：有人批量导入几百篇时，别人传一篇最多等一两个任务，不用排在几百篇后面
  （多人验证 2026-12-14 #12）。不按企业分队列：企业多了队列也跟着多，先按批量大小分。

★ worker 只用 prefork 池。每个子进程一个事件循环（worker_process_init 里建），任务体用
  run_async(coro) 跑在这个循环上 —— 复用 api 侧的 async 仓储与客户端，不维护两套 DB 访问代码。
★ 系统参数（settings.py 的 param 字段）：子进程起来时读一次库里的值；之后每个任务开跑前看一眼
  有没有改过（一条很小的查询）—— worker 没有常驻的事件循环跑 ServiceParams 的后台轮询。
★ 日志由服务底座管（JSON、带请求号）：不让 Celery 接管根 logger，也不改写标准输出。
★ 每个任务一个新的请求号，另记下是哪次请求投递的（caused_by，跟着消息头走）。
★ acks_late + reject_on_worker_lost：worker 子进程被杀时任务回到队列，由下一个 worker 续跑
  （runner 会从已完成的阶段之后继续）。visibility_timeout 设得很长：它到期会导致重复投递，
  不能当超时用。整个 Pod 被杀时消息要等它到期才回来 —— 入库的恢复靠 API 的入库巡检
  （document/runner.py StallSweeper），不靠这里。
"""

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

#: 消息头里放「是哪次请求投递的」
_CAUSED_BY = "caused_by"


class _TracedTask(Task):  # type: ignore[misc]
    """任务体在自己的后台上下文里跑：日志、对外调用带着这个任务的编号。"""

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
            from ..ops.capacity import CONFIG_KEYS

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
    """子进程级 Runtime（模型、Qdrant、Redis 连接都绑定在本进程的事件循环上）。"""
    global _runtime
    if _runtime is None:
        from ..runtime import build_runtime

        _runtime = build_runtime(get_settings())
    return _runtime


@celery_setup_logging.connect
def _keep_logging(**_: Any) -> None:
    """有人接这个信号，Celery 就不动日志：主进程的日志 __main__ 已经开好了。"""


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
    # 子进程不是 fork 出来的时候设置是新建的：先读一次库里的系统参数
    preload(get_settings(), get_settings().database_dsn())
    # ★ 每个子进程各装一份：BatchSpanProcessor 的导出线程不能跨 fork 继承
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
