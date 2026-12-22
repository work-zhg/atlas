"""Drain：停机时先从负载均衡上摘下来，再停（横向扩展设计 §3.1）。

收到 SIGTERM（K8s 停 Pod）以后：

    1. 就绪探针改回 503，同时调宿主给的回调：关事件流、不再接新活、开始交接
    2. 再等 delay_s 秒，照常处理请求 —— 「这个 Pod 不要了」要一会儿才传到每个转发流量的地方，
       这几秒里还会有新请求发过来，立刻关端口它们就会失败
    3. 交给 uvicorn：不接新连接，等手上的请求结束（上限见 server.GRACEFUL_S），再走 lifespan 的收尾

★ 为什么不能等 lifespan 收尾时才开始：uvicorn 要等进行中的响应都结束才走 lifespan 收尾，而事件流
  永远不自己结束。不在信号到达的那一刻就通知它们，进程只会等到被 K8s 强杀。
★ 只有跑在 K8s 里才等这几秒：本机开发（Ctrl-C、改代码自动重启）前面没有负载均衡，立刻停。
★ 第二次 SIGTERM 不再等。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from types import FrameType
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

__all__ = ["PROBE_PATHS", "Drain"]

logger = logging.getLogger(__name__)

#: 探针的路径：每几秒一次，链路和访问统计里要排除
PROBE_PATHS = frozenset({"/healthz", "/readyz"})

#: 摘流要多久才传到各处（kube-proxy、Ingress）：K8s 上通常 1～3 秒
DELAY_S = 5.0


def _behind_balancer() -> bool:
    """kubelet 给每个 Pod 都注入这个变量（enableServiceLinks 关掉也有）。"""
    return "KUBERNETES_SERVICE_HOST" in os.environ


class Drain:
    """一个进程的「在服务 / 正在停」。每个应用一个，create_app 里建。"""

    def __init__(self, *, delay_s: float | None = None) -> None:
        """delay_s：摘流以后再等几秒；默认在 K8s 里 5 秒、别处 0。"""
        self._delay_s = delay_s if delay_s is not None else (DELAY_S if _behind_balancer() else 0.0)
        self._callbacks: tuple[Callable[[], None], ...] = ()
        self._draining = False

    @property
    def draining(self) -> bool:
        """正在停：长连接看到它就收尾（让客户端重连到别的副本），后台任务看到它就不再接新活。"""
        return self._draining

    def begin(self) -> None:
        """开始停机：就绪探针改回 503、调回调。重复调没有作用。信号处理会调；测试也直接调。"""
        if self._draining:
            return
        self._draining = True
        logger.info("开始停机：不再就绪")
        for callback in self._callbacks:
            try:
                callback()
            except Exception:
                logger.exception("停机回调失败，继续停")

    def mount(self, app: FastAPI, *, detail: Callable[[], Mapping[str, Any]] | None = None) -> None:
        """探针：/healthz 进程活着就 200；/readyz 正在停时 503。

        ★ 就绪只回答「能不能接新请求」，不查库、不问下游：依赖一抖就把所有副本一起摘掉，
          等于自己把整个服务停了；忙的时候探针也不会因为排队等连接而超时。
        detail：就绪时额外带上的几个字段（给运维看，如 KMS 当前的根密钥编号）。
        """

        @app.get("/healthz", include_in_schema=False)
        async def healthz() -> dict[str, str]:
            return {"status": "ok"}

        @app.get("/readyz", include_in_schema=False)
        async def readyz() -> JSONResponse:
            if self._draining:
                return JSONResponse({"status": "draining"}, status_code=503)
            return JSONResponse({"status": "ok", **(detail() if detail else {})})

    @contextlib.asynccontextmanager
    async def running(self, *on_drain: Callable[[], None]) -> AsyncIterator[None]:
        """宿主的 lifespan 里包住 yield：这段时间由它接管停机信号。

        on_drain：停机一开始就调（在事件循环上、只调一次）。要做久一点的，自己起任务。
        ★ 退出时也算开始停机：没经过信号的停机（测试、uvicorn 自己决定退出）同样要调到回调。
        """
        self._draining, self._callbacks = False, on_drain
        restore = self._capture()
        try:
            yield
        finally:
            restore()
            self.begin()

    def _capture(self) -> Callable[[], None]:
        """★ 只有主线程能装信号处理；测试里应用跑在别的线程，跳过。"""
        if threading.current_thread() is not threading.main_thread():
            return lambda: None
        loop = asyncio.get_running_loop()
        # 应用启动时 uvicorn 已经装好它自己的处理，这里包在它外面，等够了再转给它
        previous = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}

        def forward(signum: int, frame: FrameType | None) -> None:
            handler = previous[signal.Signals(signum)]
            if callable(handler):
                handler(signum, frame)

        def on_term(signum: int, frame: FrameType | None) -> None:
            if self._draining or self._delay_s <= 0:
                loop.call_soon_threadsafe(self.begin)
                forward(signum, frame)
                return
            loop.call_soon_threadsafe(self.begin)
            loop.call_soon_threadsafe(loop.call_later, self._delay_s, forward, signum, None)

        def on_int(signum: int, frame: FrameType | None) -> None:
            loop.call_soon_threadsafe(self.begin)
            forward(signum, frame)

        signal.signal(signal.SIGTERM, on_term)
        signal.signal(signal.SIGINT, on_int)

        def restore() -> None:
            for sig, handler in previous.items():
                signal.signal(sig, handler)

        return restore
