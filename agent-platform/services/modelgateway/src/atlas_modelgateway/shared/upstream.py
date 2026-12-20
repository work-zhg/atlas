"""连上游：唯一连供应商的地方（UpstreamClient），连之前查地址并绑定校验后的 IP（AddressGuard）。

★ 上游地址是租户自己填的，网关替它去连。平台内部服务之间凭请求头上的身份互相信任，租户能让网关
  去连内部地址，就等于借网关冒充别人。规则、解析、钉 IP 都在 atlas_netguard（只连公网 + 部署时
  放行的网段 settings.upstream_allow_cidrs），这里只把它的错误换成「上游连不上」。
★ 防 DNS 重绑定（TOCTOU）：直连时在建 TCP 连接那一刻一次性解析域名、逐个校验全部 IP，直接连校验
  通过的 IP 字面量，Host 头与 TLS SNI 仍是原主机名（atlas_netguard.pin）；同时显式禁掉重定向
  （follow_redirects=False）。
★ 出网代理（proxy）：海外域名在内网集群往往没有公网 DNS，不应在网关本机做外网域名解析；改为本地做
  静态 IP 与集群内网域名拦截（localhost / 无点短名 / .svc / .cluster.local / .internal / .local），
  由出网代理自己解析外网域名。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx
from atlas_netguard import AddressBlocked, AddressPolicy, AddressUnresolvable, IPAddress, pin
from atlas_netguard import AddressGuard as _NetGuard

from .kernel import Egress, FailureKind, UpstreamFailure

logger = logging.getLogger(__name__)

__all__ = ["AddressGuard", "UpstreamClient", "UpstreamError"]


class UpstreamError(Exception):
    """一次尝试在拿到回答之前就失败了（连不上、超时、上游回了错误状态码）。"""

    def __init__(self, failure: UpstreamFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure


def _overloaded(message: str, *, timeout: bool = False) -> UpstreamError:
    return UpstreamError(UpstreamFailure(FailureKind.OVERLOADED, message, timeout=timeout))


class AddressGuard:
    """enabled=False：不按地址拦（测试里供应商是本机替身），解析照常。"""

    def __init__(self, allow_cidrs: Iterable[str] = (), *, enabled: bool = True) -> None:
        policy = AddressPolicy.of(public_only=enabled, allowed=allow_cidrs)
        self._guard = _NetGuard(policy)
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]:
        """解析主机名并校验每一个 IP → 校验通过的 IP（连接时直接连它们，见 atlas_netguard.pin）。"""
        try:
            return await self._guard.resolve(host, port)
        except AddressBlocked as exc:
            raise _overloaded(f"上游地址 {exc}") from exc
        except AddressUnresolvable as exc:
            raise _overloaded(f"上游地址{exc}") from exc

    async def check(self, url: str) -> None:
        """解析出来的每个地址都不能是内部地址；解析不了按连不上处理。"""
        if not self._enabled:
            return
        parts = urlsplit(url)
        host = parts.hostname or ""
        if not host:
            raise _overloaded(f"上游地址 {url!r} 里没有主机名")
        await self.resolve(host, parts.port or (443 if parts.scheme == "https" else 80))

    def check_proxy(self, url: str) -> None:
        """经出网代理连接时的本地检查：不解析外网域名，只拦内部 IP 与集群内网主机名。"""
        reason = self.validate_static(url)
        if reason:
            raise _overloaded(f"上游地址 {urlsplit(url).hostname or url!r}：{reason}，不连")

    def validate_static(self, url: str) -> str | None:
        """登记时及代理模式的静态检查（不解析域名）：内部 IP 或集群内网域名直接拒绝。"""
        if not self._enabled:
            return None if urlsplit(url).hostname else "地址里没有主机名"
        return self._guard.static_reason(url)


class UpstreamClient:
    """连接池按出网方式分两份：直连（IP 绑定防重绑定）、经出网代理（静态防内网穿透）。"""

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
            raise _overloaded(f"上游地址 {url!r} 不合法")
        use_proxy = (
            egress is Egress.PROXY and self._proxy is not None and not self._custom_transport
        )
        if use_proxy:
            if hasattr(self.guard, "check_proxy"):
                self.guard.check_proxy(url)
            else:
                reason = self.guard.validate_static(url)
                if reason:
                    raise _overloaded(f"上游地址 {parts.hostname}：{reason}，不连")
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
        """发出请求，拿到响应头就返回（流式时回答体还没读）。连不上、超时抛 UpstreamError。"""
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
                # 复用了对方已经关掉的空闲连接（"Server disconnected without sending a response"）：
                # 请求没被处理，坏连接已被连接池丢掉 —— 换新连接透明地重发一次，不算上游故障，
                # 不然一次断连就会让只有一条线路的模型进冷却（12-17 qwen4 验证 PPT）
                logger.info("上游断开了复用的连接，重发一次：%s", exc)
                return await self._send_once(client, request, stream, read_timeout_s)
        except UpstreamError:
            raise
        except TimeoutError as exc:
            raise _overloaded("等不到上游的回答（超时）", timeout=True) from exc
        except httpx.TimeoutException as exc:
            raise _overloaded(f"等不到上游的回答（{type(exc).__name__}）", timeout=True) from exc
        except httpx.HTTPError as exc:
            raise _overloaded(f"连不上上游：{type(exc).__name__}: {exc}") from exc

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
