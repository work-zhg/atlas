from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import httpx
from atlas_kmsclient import KmsClient, KmsError
from atlas_netguard import pin

from ..i18n import t
from ..kms import UPSTREAM_KEY, seal
from ..settings import GatewaySettings
from . import ConnectProblem, DiscoveryFailed, UpstreamUnavailable, describe_error
from .base import Upstream
from .credentials import TokenCache
from .grpc import GrpcConverter
from .guard import address_guard, upstream_errors
from .kinds import ServiceKind
from .mcp import McpProxy
from .rest import RestConverter
from .spec import Discovered, ToolBinding, UpstreamAuth, UpstreamSpec

__all__ = ["UpstreamGateway"]


class UpstreamGateway:
    def __init__(self, settings: GatewaySettings, kms: KmsClient) -> None:
        self.kms = kms
        self.guard = address_guard(settings.upstream_allow_cidrs)
        timeout = httpx.Timeout(
            connect=settings.connect_timeout_s, read=None, write=60.0, pool=30.0
        )
        limits = httpx.Limits(max_connections=1000, max_keepalive_connections=100)
        self.http = httpx.AsyncClient(
            timeout=timeout,
            transport=pin(httpx.AsyncHTTPTransport(limits=limits, trust_env=False), self.guard),
            trust_env=False,
            follow_redirects=False,
        )
        self.platform_http = httpx.AsyncClient(
            timeout=timeout, limits=limits, trust_env=False, follow_redirects=False
        )
        self.tokens = TokenCache(self.http)
        self.platform_tokens = TokenCache(self.platform_http)
        self._grpc = GrpcConverter(guard=self.guard)
        self._mcp = McpProxy(guard=self.guard)
        self._upstreams: dict[str, Upstream] = {
            "mcp": self._mcp,
            "rest": RestConverter(self.http, platform=self.platform_http),
            "grpc": self._grpc,
        }

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.platform_http.aclose()
        await self._grpc.aclose()
        await self._mcp.aclose()

    async def seal(self, secret: str) -> str:
        return await seal(self.kms, UPSTREAM_KEY, secret)

    async def unseal(self, spec: UpstreamSpec) -> UpstreamSpec:
        cred = spec.credential
        if not cred.sealed:
            return spec
        try:
            plain = (await self.kms.decrypt(cred.sealed)).get_secret_value()
        except KmsError as exc:
            raise UpstreamUnavailable(t("credential.unreadable", exc=exc)) from exc
        return replace(spec, credential=replace(cred, secret=plain, sealed=None))

    async def check_addresses(self, spec: UpstreamSpec) -> None:
        await self._check(spec)

    async def _check(self, spec: UpstreamSpec) -> None:
        if not spec.platform:
            with upstream_errors():
                # 逐个：一个服务就一两个地址，各自解析、各自判断
                for target in spec.targets():
                    await self.guard.check(target)

    async def discover(self, spec: UpstreamSpec, *, timeout_s: float) -> Discovered:
        try:
            if spec.kind != ServiceKind.GRPC or spec.descriptor is None:
                await self._check(spec)
            spec = await self.unseal(spec)
            with upstream_errors():
                auth = await self._auth(spec)
                return await self._upstream(spec).discover(spec, auth, timeout_s=timeout_s)
        except UpstreamUnavailable as exc:
            raise DiscoveryFailed.of(exc) from exc

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        spec = await self.unseal(spec)
        with upstream_errors():
            auth = await self._auth(spec)
            return await self._upstream(spec).call(spec, binding, arguments, auth, identity)

    async def probe(self, url: str, *, platform: bool = False) -> None:
        http = self.platform_http if platform else self.http
        try:
            with upstream_errors():
                await http.get(url, timeout=10.0)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(describe_error(exc)) from exc

    def _upstream(self, spec: UpstreamSpec) -> Upstream:
        return self._upstreams[spec.kind]

    async def _auth(self, spec: UpstreamSpec) -> UpstreamAuth:
        cred = spec.credential
        try:
            headers, query = await cred.http(self.platform_tokens if spec.platform else self.tokens)
        except httpx.HTTPStatusError as exc:
            refused = exc.response.status_code < 500
            problem = ConnectProblem.CREDENTIAL_REJECTED if refused else ConnectProblem.UNREACHABLE
            raise UpstreamUnavailable(t("credential.fetchFailed", exc=exc), problem) from exc
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(t("credential.fetchFailed", exc=exc)) from exc
        return UpstreamAuth(headers, query, tuple(cred.grpc_metadata()))
