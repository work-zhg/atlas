"""装在每个 HTTP 应用最外层的东西：请求号、访问日志、指标、错误翻译。

app = FastAPI(...)
... 各服务自己的中间件、路由 ...
install(app, catalog=CATALOG)      # ★ 放在 create_app 的最后：它要在最外层
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from atlas_base import (
    REQUEST_ID_HEADER,
    RequestContext,
    entering,
    new_request_id,
    parse_request_id,
)
from atlas_lifecycle import PROBE_PATHS
from fastapi import FastAPI

from .errors import ErrorBody, ErrorCatalog, ErrorTranslator
from .metrics import IN_PROGRESS, REQUEST_SECONDS, REQUESTS

__all__ = ["RequestTelemetry", "install"]

access_log = logging.getLogger("atlas.access")

_HEADER = REQUEST_ID_HEADER.lower().encode("ascii")

#: 客户端没等到响应就断开（nginx 的约定）
_CLIENT_GONE = 499


def install(
    app: FastAPI,
    *,
    catalog: ErrorCatalog | None = None,
    unavailable: tuple[type[Exception], ...] = (),
    protocol: Callable[[ErrorBody], dict[str, Any]] = ErrorBody.json,
) -> ErrorTranslator:
    """参数见 ErrorTranslator。catalog 是服务的 errors.CATALOG；没有自己的错误码的应用不用给。"""
    errors = ErrorTranslator(
        catalog=catalog or ErrorCatalog(), unavailable=unavailable, protocol=protocol
    )
    errors.install(app)
    app.add_middleware(RequestTelemetry, errors=errors)
    return errors


class RequestTelemetry:
    """纯 ASGI 中间件：每个请求一个编号，一行访问日志，一笔指标；没人接住的异常变成 500。

    ★ 在最外层：连「没登录」这种最早的拒绝也有编号、有日志。
    ★ 日志里写的是路由模板，不写真实路径和查询串：有的路径里带着令牌（文件预览）。各种编号在
      业务自己的日志里，按请求号能连起来。
    """

    def __init__(self, app: Any, *, errors: ErrorTranslator) -> None:
        self._app = app
        self._errors = errors

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        given = next((v for k, v in scope["headers"] if k == _HEADER), b"")
        request_id = parse_request_id(given.decode("latin-1")) or new_request_id()
        with entering(RequestContext(request_id)):
            if scope["path"] in PROBE_PATHS:
                await self._app(scope, receive, send)
            elif scope["type"] == "http":
                await self._http(scope, receive, send, request_id)
            else:
                await self._websocket(scope, receive, send)

    async def _http(self, scope: Any, receive: Any, send: Any, request_id: str) -> None:
        started = time.perf_counter()
        status, streaming = 0, False

        async def observed(message: Any) -> None:
            nonlocal status, streaming
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                streaming = any(
                    k.lower() == b"content-type" and v.startswith(b"text/event-stream")
                    for k, v in headers
                )
                # 转发上游响应的接口可能带着上游的编号：以自己的为准
                headers = [(k, v) for k, v in headers if k.lower() != _HEADER]
                message = {
                    **message,
                    "headers": [*headers, (_HEADER, request_id.encode("ascii"))],
                }
            await send(message)

        IN_PROGRESS.inc()
        try:
            try:
                await self._app(scope, receive, observed)
            except Exception as exc:
                where = f"{scope['method']} {_route(scope)}"
                if status:  # 响应已经发了一半，改不了状态码：记下来，让服务器断开连接
                    access_log.exception("%s 响应发到一半失败", where)
                    raise
                await self._errors.respond(exc, where)(scope, receive, observed)
        finally:
            IN_PROGRESS.dec()
            seconds = time.perf_counter() - started
            route, method = _route(scope), scope["method"]
            code = status or _CLIENT_GONE
            REQUESTS.labels(method, route, str(code)).inc()
            if not streaming:
                REQUEST_SECONDS.labels(method, route).observe(seconds)
            access_log.log(
                logging.WARNING if code >= 500 else logging.INFO,
                "%s %s → %d",
                method,
                route,
                code,
                extra={"status": code, "ms": round(seconds * 1000, 1)},
            )

    async def _websocket(self, scope: Any, receive: Any, send: Any) -> None:
        started = time.perf_counter()
        IN_PROGRESS.inc()
        try:
            await self._app(scope, receive, send)
        finally:
            IN_PROGRESS.dec()
            route = _route(scope)
            REQUESTS.labels("WEBSOCKET", route, "101").inc()
            access_log.info(
                "WEBSOCKET %s 断开",
                route,
                extra={"ms": round((time.perf_counter() - started) * 1000, 1)},
            )


def _route(scope: Any) -> str:
    """路由模板；没有对上任何路由的都算同一类，不然扫地址的人能造出无数条线。"""
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "(没有这个地址)"
