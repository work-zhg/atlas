from __future__ import annotations

import logging
import threading
import weakref
from collections.abc import Iterable, Iterator
from socketserver import TCPServer, ThreadingMixIn
from typing import Any, Protocol
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from prometheus_client import REGISTRY, Counter, Gauge, Histogram, make_wsgi_app
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector

from .logs import ServiceIdentity

__all__ = [
    "CALLS",
    "CALL_SECONDS",
    "IN_PROGRESS",
    "REQUESTS",
    "REQUEST_SECONDS",
    "serve_metrics",
    "watch_engine",
    "watch_jobs",
]

logger = logging.getLogger(__name__)

_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 1.5, 2, 3, 5, 10, 30, 60)

REQUESTS = Counter("http_requests_total", "收到的请求数", ["method", "route", "status"])
REQUEST_SECONDS = Histogram(
    "http_request_duration_seconds",
    "处理一个请求用了多久。事件流、WebSocket 不算：它们开多久取决于用户",
    ["method", "route"],
    buckets=_BUCKETS,
)
IN_PROGRESS = Gauge("http_requests_in_progress", "正在处理的请求（含事件流、WebSocket）")

CALLS = Counter(
    "http_client_requests_total",
    "对外调用的次数。outcome：ok、client_error（4xx）、server_error（5xx）、unreachable（连不上、超时）",
    ["target", "outcome"],
)
CALL_SECONDS = Histogram(
    "http_client_duration_seconds", "对外调用到收到响应头用了多久", ["target"], buckets=_BUCKETS
)
_INFO = Gauge("atlas_service_info", "服务的版本；值恒为 1", ["service", "process", "version"])


class _JobSource(Protocol):
    def metrics(self) -> Iterable[Any]: ...


class _Watched(Collector):
    def __init__(self) -> None:
        self._engines: weakref.WeakSet[Any] = weakref.WeakSet()
        self._jobs: weakref.WeakSet[Any] = weakref.WeakSet()
        self._lock = threading.Lock()

    def add_engine(self, engine: Any) -> None:
        with self._lock:
            self._engines.add(engine)

    def add_jobs(self, jobs: Any) -> None:
        with self._lock:
            self._jobs.add(jobs)

    def describe(self) -> Iterator[Metric]:
        return iter(())

    def collect(self) -> Iterator[Metric]:
        with self._lock:
            engines, schedulers = list(self._engines), list(self._jobs)
        yield from self._pools(engines)
        yield from self._job_runs(schedulers)

    @staticmethod
    def _pools(engines: list[Any]) -> Iterator[Metric]:
        used = limit = 0
        for engine in engines:
            pool = engine.sync_engine.pool
            if not hasattr(pool, "checkedout"):
                continue
            used += pool.checkedout()
            limit += pool.size() + max(0, pool._max_overflow)
        yield GaugeMetricFamily("db_pool_connections_in_use", "正在用的数据库连接", value=used)
        yield GaugeMetricFamily("db_pool_connections_limit", "最多能开几个数据库连接", value=limit)

    @staticmethod
    def _job_runs(schedulers: list[Any]) -> Iterator[Metric]:
        failing = GaugeMetricFamily(
            "job_consecutive_failures", "后台任务连着失败了几次", labels=["job"]
        )
        finished = GaugeMetricFamily(
            "job_last_success_timestamp_seconds", "后台任务上次成功是什么时候", labels=["job"]
        )
        for scheduler in schedulers:
            for m in scheduler.metrics():
                failing.add_metric([m.type], m.consecutive_failures)
                if m.last_success_at is not None:
                    finished.add_metric([m.type], m.last_success_at.timestamp())
        yield failing
        yield finished


_watched = _Watched()
REGISTRY.register(_watched)


def watch_engine(engine: Any) -> None:
    _watched.add_engine(engine)


def watch_jobs(jobs: _JobSource) -> None:
    _watched.add_jobs(jobs)


def serve_metrics(port: int, identity: ServiceIdentity) -> bool:
    _INFO.labels(identity.service, identity.process, identity.version).set(1)
    if port <= 0:
        return False
    try:
        server = make_server("", port, make_wsgi_app(), _MetricsServer, _Quiet)
    except OSError as exc:
        logger.warning("指标端口 %d 开不了，这个进程没有指标：%s", port, exc)
        return False
    threading.Thread(target=server.serve_forever, name="metrics", daemon=True).start()
    return True


class _MetricsServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def server_bind(self) -> None:
        TCPServer.server_bind(self)
        self.server_name, self.server_port = "metrics", self.server_address[1]
        self.setup_environ()


class _Quiet(WSGIRequestHandler):
    def log_message(self, format: str, *args: Any) -> None: ...
