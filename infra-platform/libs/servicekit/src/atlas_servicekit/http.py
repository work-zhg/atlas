from __future__ import annotations

import time
from typing import Any

import httpx
from atlas_base import outbound_headers

from .metrics import CALL_SECONDS, CALLS

__all__ = ["internal_client", "observed_transport"]

_READS = frozenset({"GET", "HEAD"})
_DROPPED = (httpx.RemoteProtocolError, httpx.ReadError)


class _Observed(httpx.AsyncBaseTransport):
    def __init__(self, target: str, inner: httpx.AsyncBaseTransport, *, internal: bool) -> None:
        self._target = target
        self._inner = inner
        self._internal = internal

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._internal:
            for name, value in outbound_headers().items():
                request.headers.setdefault(name, value)
        started = time.perf_counter()
        outcome = "unreachable"
        try:
            response = await self._answer(request)
            outcome = (
                "ok"
                if response.status_code < 400
                else "client_error"
                if response.status_code < 500
                else "server_error"
            )
            return response
        finally:
            CALLS.labels(self._target, outcome).inc()
            CALL_SECONDS.labels(self._target).observe(time.perf_counter() - started)

    async def _answer(self, request: httpx.Request) -> httpx.Response:
        try:
            return await self._inner.handle_async_request(request)
        except _DROPPED:
            if not self._internal or request.method not in _READS:
                raise
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def observed_transport(
    target: str,
    inner: httpx.AsyncBaseTransport | None = None,
    *,
    internal: bool = False,
    limits: httpx.Limits | None = None,
) -> httpx.AsyncBaseTransport:
    if inner is None:
        inner = (
            httpx.AsyncHTTPTransport(limits=limits)
            if limits is not None
            else httpx.AsyncHTTPTransport()
        )
    return _Observed(target, inner, internal=internal)


def internal_client(
    target: str,
    base_url: str = "",
    *,
    timeout: float | httpx.Timeout = 5.0,
    transport: httpx.AsyncBaseTransport | None = None,
    limits: httpx.Limits | None = None,
    **options: Any,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout,
        transport=observed_transport(target, transport, internal=True, limits=limits),
        trust_env=False,
        **options,
    )
