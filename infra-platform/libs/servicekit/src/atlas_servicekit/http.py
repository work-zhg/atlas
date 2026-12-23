"""调平台内部的服务。

    self._http = internal_client("usercenter", settings.uc_base_url, timeout=5.0)

比直接建 httpx.AsyncClient 多三件事：带上请求号；按对方是谁记次数、耗时、连不上几次；不走系统代理。
★ 只给平台内部的服务用。调外部的（模型厂商、企业的系统）用 observed_transport：只记指标，
  不带请求号。
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from atlas_base import outbound_headers

from .metrics import CALL_SECONDS, CALLS

__all__ = ["internal_client", "observed_transport"]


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
            response = await self._inner.handle_async_request(request)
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

    async def aclose(self) -> None:
        await self._inner.aclose()


def observed_transport(
    target: str,
    inner: httpx.AsyncBaseTransport | None = None,
    *,
    internal: bool = False,
    limits: httpx.Limits | None = None,
) -> httpx.AsyncBaseTransport:
    """包一层记指标的。target 是对方的名字，取值要有限（usercenter、kms……），不能是地址。"""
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
    """transport 可注入（测试里的假服务）。"""
    return httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout,
        transport=observed_transport(target, transport, internal=True, limits=limits),
        trust_env=False,
        **options,
    )
