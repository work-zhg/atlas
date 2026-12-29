from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from atlas_base import (
    CAUSED_BY_HEADER,
    LOCALE_HEADER,
    REQUEST_ID_HEADER,
    SOURCE_LOCALE,
    RequestContext,
    entering,
    match_locale,
    new_request_id,
    parse_request_id,
)
from atlas_lifecycle import PROBE_PATHS
from fastapi import FastAPI

from .errors import ErrorBody, ErrorCatalog, ErrorTranslator
from .metrics import IN_PROGRESS, REQUEST_SECONDS, REQUESTS
from .spoken import speak_the_language_of_the_request

__all__ = ["RequestTelemetry", "install"]

access_log = logging.getLogger("atlas.access")

_HEADER = REQUEST_ID_HEADER.lower().encode("ascii")
_CAUSED_BY = CAUSED_BY_HEADER.lower().encode("ascii")
_LOCALE = LOCALE_HEADER.lower().encode("ascii")

_CLIENT_GONE = 499


def install(
    app: FastAPI,
    *,
    catalog: ErrorCatalog | None = None,
    unavailable: tuple[type[Exception], ...] = (),
    protocol: Callable[[ErrorBody], dict[str, Any]] = ErrorBody.json,
) -> ErrorTranslator:
    errors = ErrorTranslator(
        catalog=catalog or ErrorCatalog(), unavailable=unavailable, protocol=protocol
    )
    errors.install(app)
    app.add_middleware(RequestTelemetry, errors=errors)
    speak_the_language_of_the_request(app.routes)
    return errors


def _id_in(value: bytes | None) -> str | None:
    return parse_request_id((value or b"").decode("latin-1"))


class RequestTelemetry:
    def __init__(self, app: Any, *, errors: ErrorTranslator) -> None:
        self._app = app
        self._errors = errors

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        given = {k: v for k, v in scope["headers"] if k in (_HEADER, _CAUSED_BY, _LOCALE)}
        request_id = _id_in(given.get(_HEADER)) or new_request_id()
        context = RequestContext(
            request_id,
            caused_by=_id_in(given.get(_CAUSED_BY)) or "",
            locale=match_locale(given.get(_LOCALE, b"").decode("latin-1")) or SOURCE_LOCALE,
        )
        with entering(context):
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
                if status:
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
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "(没有这个地址)"
