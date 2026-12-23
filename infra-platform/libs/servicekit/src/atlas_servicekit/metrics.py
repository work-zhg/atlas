"""指标：每个服务自动有的那些，和自己另加的，都从 /metrics（单独的端口）取走。

★ 分类只用「有限几个」的东西：接口、状态码、对方是谁。企业、用户、各种编号不做分类 ——
  每多一个取值就多一条线，指标库会先垮掉。要按企业看，去日志里搜，或者用报表平台。
★ 接口记的是路由模板（/v1/boards/{board}），不是真实路径，同一个道理。
"""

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

#: 接口耗时、调用耗时共用的档位（秒）。告警看的是 2 秒，所以 1～5 秒之间分得细一些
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
    """atlas_jobs 的 JobScheduler。只认这一个方法，底座不依赖定时任务库。"""

    def metrics(self) -> Iterable[Any]: ...


class _Watched(Collector):
    """取指标的那一刻才去看的：连接池用了多少、后台任务上次成功是什么时候。"""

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
            if not hasattr(pool, "checkedout"):  # NullPool：迁移、命令行用完就断，没有池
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
    """连接池的使用情况进指标。db.make_engine 会调。"""
    _watched.add_engine(engine)


def watch_jobs(jobs: _JobSource) -> None:
    """后台任务的情况进指标：没人在等的活，坏了最容易没人知道。"""
    _watched.add_jobs(jobs)


def serve_metrics(port: int, identity: ServiceIdentity) -> bool:
    """在单独的端口上开 /metrics（一个后台线程）。开不了只打一行警告：没有指标也要照常服务。"""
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
        # ★ 标准库在这里反查本机的域名，DNS 慢的时候启动会卡几十秒；指标用不到它
        TCPServer.server_bind(self)
        self.server_name, self.server_port = "metrics", self.server_address[1]
        self.setup_environ()


class _Quiet(WSGIRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        """每 15 秒取一次，不记。"""
