"""UpstreamGateway：上游接入的唯一入口，进程内一份。

    discover   服务目录登记前预览、登记、重新导入、刷新时：发现能转换成哪些工具
    call       工具调用（数据面、试调）：按工具的映射调上游，结果统一成 MCP 的 CallToolResult

先按服务类型选上游（扩展点 Upstream），把上游凭据变成请求头、查询参数或 gRPC metadata，再交给它。
HTTP 连接、OAuth2 Token、gRPC 连接和描述池在这里复用。

★ 租户填的上游地址不能指向平台内部（guard.py）：登记时查一遍；真正连接时 HTTP 在建 TCP 连接那一刻
  解析、检查、直接连检查过的 IP，gRPC 按检查过的 IP 建连接。平台服务不查（用不钉 IP 的那份连接）：
  地址是部署时平台自己写的（运维命令行登记），租户改不了。
★ 上游凭据的保密值是 KMS 密文（mcp.upstream）：seal 加密要存库的，调上游之前 unseal 解开
  （客户端库缓存 5 分钟）。解不开按上游不可用处理。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import httpx
from atlas_kmsclient import KmsClient, KmsError
from atlas_netguard import pin

from ..kms import UPSTREAM_KEY, seal
from ..settings import GatewaySettings
from . import DiscoveryFailed, UpstreamUnavailable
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
        # ★ 不设读超时：工具调用可能要很久（超时属于流量治理，单独设计）
        timeout = httpx.Timeout(
            connect=settings.connect_timeout_s, read=None, write=60.0, pool=30.0
        )
        limits = httpx.Limits(max_connections=1000, max_keepalive_connections=100)
        # 租户的上游：连接时钉住检查过的 IP；平台服务：不查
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
        self._upstreams: dict[str, Upstream] = {
            "mcp": McpProxy(guard=self.guard),
            "rest": RestConverter(self.http, platform=self.platform_http),
            "grpc": self._grpc,
        }

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.platform_http.aclose()
        await self._grpc.aclose()

    async def seal(self, secret: str) -> str:
        """上游凭据的保密值 → 要存库的 KMS 密文。KMS 不可用、拒绝 → 503。"""
        return await seal(self.kms, UPSTREAM_KEY, secret)

    async def unseal(self, spec: UpstreamSpec) -> UpstreamSpec:
        """凭据是 KMS 密文的，解开填进 secret。解不开抛 UpstreamUnavailable。"""
        cred = spec.credential
        if not cred.sealed:
            return spec
        try:
            plain = (await self.kms.decrypt(cred.sealed)).get_secret_value()
        except KmsError as exc:
            raise UpstreamUnavailable(f"上游凭据取不到：{exc}") from exc
        return replace(spec, credential=replace(cred, secret=plain, sealed=None))

    async def check_addresses(self, spec: UpstreamSpec) -> None:
        """登记、改连接、改凭据时：地址不能指向平台内部。不行抛 UpstreamBlocked。"""
        await self._check(spec)

    async def _check(self, spec: UpstreamSpec) -> None:
        if not spec.platform:
            with upstream_errors():
                # 逐个：一个服务就一两个地址，各自解析、各自判断
                for target in spec.targets():
                    await self.guard.check(target)

    async def discover(self, spec: UpstreamSpec, *, timeout_s: float) -> Discovered:
        """→ Discovered。拉不到、解析不了抛 DiscoveryFailed（原因给管理员看）。

        timeout_s：系统参数 discovery.timeout_s（服务目录读了交进来）。
        """
        try:
            if (
                spec.kind != ServiceKind.GRPC or spec.descriptor is None
            ):  # 上传了描述文件的 gRPC 不用连
                await self._check(spec)  # 先查一遍：地址不对时给管理员的原因清楚
            spec = await self.unseal(spec)
            with upstream_errors():
                auth = await self._auth(spec)
                return await self._upstream(spec).discover(spec, auth, timeout_s=timeout_s)
        except UpstreamUnavailable as exc:  # 地址不许连、换 OAuth2 Token 失败这类
            raise DiscoveryFailed(str(exc)) from exc

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        """identity：工具调用算好的身份请求头（服务关了「传递调用者身份」就是空的）。

        抛 UpstreamUnavailable（连不上）、UpstreamError（MCP 上游回了 JSON-RPC 错误）、
        InvalidArguments（参数转不成请求）。
        """
        spec = await self.unseal(spec)
        with upstream_errors():  # 地址在连接时查（钉 IP），不另外先查一遍
            auth = await self._auth(spec)
            return await self._upstream(spec).call(spec, binding, arguments, auth, identity)

    async def probe(self, url: str) -> int:
        """「测试连接」：GET 一下地址，→ HTTP 状态码。连不上抛 UpstreamUnavailable。"""
        try:
            with upstream_errors():
                r = await self.http.get(url, timeout=10.0)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(f"{type(exc).__name__}: {exc}") from exc
        return r.status_code

    def _upstream(self, spec: UpstreamSpec) -> Upstream:
        return self._upstreams[spec.kind]

    async def _auth(self, spec: UpstreamSpec) -> UpstreamAuth:
        cred = spec.credential
        try:
            headers, query = await cred.http(self.platform_tokens if spec.platform else self.tokens)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(f"取上游凭据失败：{exc}") from exc
        return UpstreamAuth(headers, query, tuple(cred.grpc_metadata()))
