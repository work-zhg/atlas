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

PROBE_PATHS = frozenset({"/healthz", "/readyz"})

DELAY_S = 5.0


def _behind_balancer() -> bool:
    return "KUBERNETES_SERVICE_HOST" in os.environ


class Drain:
    def __init__(self, *, delay_s: float | None = None) -> None:
        self._delay_s = delay_s if delay_s is not None else (DELAY_S if _behind_balancer() else 0.0)
        self._callbacks: tuple[Callable[[], None], ...] = ()
        self._draining = False

    @property
    def draining(self) -> bool:
        return self._draining

    def begin(self) -> None:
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
        self._draining, self._callbacks = False, on_drain
        restore = self._capture()
        try:
            yield
        finally:
            restore()
            self.begin()

    def _capture(self) -> Callable[[], None]:
        if threading.current_thread() is not threading.main_thread():
            return lambda: None
        loop = asyncio.get_running_loop()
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
