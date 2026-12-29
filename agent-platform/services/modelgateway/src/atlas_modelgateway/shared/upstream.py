from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx
from atlas_base import said
from atlas_netguard import AddressBlocked, AddressPolicy, AddressUnresolvable, IPAddress, pin
from atlas_netguard import AddressGuard as _NetGuard

from ..i18n import t
from .kernel import Egress, FailureKind, UpstreamFailure

logger = logging.getLogger(__name__)

__all__ = ["AddressGuard", "UpstreamClient", "UpstreamError"]


class UpstreamError(Exception):
    def __init__(self, failure: UpstreamFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure


def _overloaded(message: str, *, timeout: bool = False) -> UpstreamError:
    return UpstreamError(UpstreamFailure(FailureKind.OVERLOADED, message, timeout=timeout))


class AddressGuard:
    def __init__(self, allow_cidrs: Iterable[str] = (), *, enabled: bool = True) -> None:
        policy = AddressPolicy.of(public_only=enabled, allowed=allow_cidrs)
        self._guard = _NetGuard(policy)
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]:
        try:
            return await self._guard.resolve(host, port)
        except AddressBlocked as exc:
            raise _overloaded(t("upstream.refused", reason=said(exc))) from exc
        except AddressUnresolvable as exc:
            raise _overloaded(t("upstream.refused", reason=said(exc))) from exc

    async def check(self, url: str) -> None:
        if not self._enabled:
            return
        parts = urlsplit(url)
        host = parts.hostname or ""
        if not host:
            raise _overloaded(t("upstream.urlNoHost", url=url))
        await self.resolve(host, parts.port or (443 if parts.scheme == "https" else 80))

    def check_proxy(self, url: str) -> None:
        reason = self.validate_static(url)
        if reason:
            raise _overloaded(_refused(urlsplit(url).hostname or url, reason))

    def validate_static(self, url: str) -> str | None:
        if not self._enabled:
            return None if urlsplit(url).hostname else t("upstream.noHost")
        return self._guard.static_reason(url)


def _refused(host: str, reason: str) -> str:
    return t("upstream.hostRefused", host=host, reason=reason)


class UpstreamClient:
    def __init__(
        self,
        *,
        guard: Any,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        connect_timeout_s: float = 10.0,
    ) -> None:
        self.guard = guard
        self._custom_transport = transport is not None
        timeout = httpx.Timeout(connect=connect_timeout_s, read=None, write=60.0, pool=30.0)
        limits = httpx.Limits(max_connections=1000, max_keepalive_connections=200)
        if transport is not None:
            self._direct = httpx.AsyncClient(
                timeout=timeout, limits=limits, transport=transport, follow_redirects=False
            )
            self._proxy: httpx.AsyncClient | None = httpx.AsyncClient(
                timeout=timeout,
                limits=limits,
                proxy=proxy,
                transport=transport,
                follow_redirects=False,
            )
        else:
            direct_transport = httpx.AsyncHTTPTransport(limits=limits, trust_env=False)
            if isinstance(guard, AddressGuard):
                pin(direct_transport, guard)
            self._direct = httpx.AsyncClient(
                timeout=timeout,
                transport=direct_transport,
                trust_env=False,
                follow_redirects=False,
            )
            self._proxy = (
                httpx.AsyncClient(
                    timeout=timeout,
                    limits=limits,
                    proxy=proxy,
                    trust_env=False,
                    follow_redirects=False,
                )
                if proxy
                else None
            )

    def client(self, egress: Egress) -> httpx.AsyncClient:
        if egress is Egress.PROXY and self._proxy is not None:
            return self._proxy
        return self._direct

    async def _precheck(self, url: str, egress: Egress) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise _overloaded(t("upstream.badUrl", url=url))
        use_proxy = (
            egress is Egress.PROXY and self._proxy is not None and not self._custom_transport
        )
        if use_proxy:
            if hasattr(self.guard, "check_proxy"):
                self.guard.check_proxy(url)
            else:
                reason = self.guard.validate_static(url)
                if reason:
                    raise _overloaded(_refused(parts.hostname, reason))
            return
        if self._custom_transport or not isinstance(self.guard, AddressGuard):
            await self.guard.check(url)

    async def send(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: Any,
        egress: Egress,
        stream: bool,
        read_timeout_s: float | None,
        method: str = "POST",
    ) -> httpx.Response:
        await self._precheck(url, egress)
        client = self.client(egress)
        request = client.build_request(
            method,
            url,
            headers=dict(headers),
            json=body if method == "POST" else None,
            timeout=httpx.Timeout(
                connect=client.timeout.connect,
                read=None if stream else read_timeout_s,
                write=60.0,
                pool=30.0,
            ),
        )
        try:
            try:
                return await self._send_once(client, request, stream, read_timeout_s)
            except httpx.RemoteProtocolError as exc:
                logger.info("上游断开了复用的连接，重发一次：%s", exc)
                return await self._send_once(client, request, stream, read_timeout_s)
        except UpstreamError:
            raise
        except TimeoutError as exc:
            raise _overloaded(t("call.upstreamTimeout"), timeout=True) from exc
        except httpx.TimeoutException as exc:
            raise _overloaded(
                t("upstream.timeout", reason=type(exc).__name__), timeout=True
            ) from exc
        except httpx.HTTPError as exc:
            raise _overloaded(
                t("upstream.unreachable", reason=f"{type(exc).__name__}: {exc}")
            ) from exc

    @staticmethod
    async def _send_once(
        client: httpx.AsyncClient,
        request: httpx.Request,
        stream: bool,
        read_timeout_s: float | None,
    ) -> httpx.Response:
        if stream:
            return await asyncio.wait_for(client.send(request, stream=True), read_timeout_s)
        return await client.send(request)

    async def aclose(self) -> None:
        await self._direct.aclose()
        if self._proxy is not None:
            await self._proxy.aclose()
