from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx2
from atlas_netguard import AddressError, AddressGuard, pin
from mcp.shared._httpx_utils import MCP_DEFAULT_SSE_READ_TIMEOUT, MCP_DEFAULT_TIMEOUT
from mcp.shared.exceptions import MCPError

from ..i18n import t
from . import (
    DiscoveryFailed,
    UpstreamError,
    UpstreamUnavailable,
    describe_error,
    root_causes,
    trace_headers,
)
from .guard import as_upstream_error
from .spec import Discovered, ToolBinding, UpstreamAuth, UpstreamSpec

__all__ = ["TRANSPORTS", "McpProxy", "McpUpstream"]

TRANSPORTS = ("streamable", "sse")

KEEPALIVE_S = 2.0


class McpUpstream:
    def __init__(
        self,
        url: str,
        *,
        transport: str,
        headers: Mapping[str, str],
        connections: httpx2.AsyncBaseTransport,
    ) -> None:
        self.url = url
        self.transport = transport
        self.headers = dict(headers)
        self.connections = connections

    def _transport(self, extra: Mapping[str, str] | None = None) -> Any:
        from fastmcp.client.transports import SSETransport, StreamableHttpTransport

        headers = {**self.headers, **(extra or {})}
        factory = _client_factory(self.connections)
        if self.transport == "sse":
            return SSETransport(self.url, headers=headers, httpx_client_factory=factory)
        return StreamableHttpTransport(self.url, headers=headers, httpx_client_factory=factory)

    async def list_tools(self, *, timeout_s: float) -> list[dict[str, Any]]:
        from fastmcp import Client

        try:
            async with asyncio.timeout(timeout_s):
                async with Client(self._transport(), mode="legacy") as client:
                    tools = await client.list_tools(max_pages=100)
        except Exception as exc:
            raise _unavailable(exc) from exc
        return [t.model_dump(by_alias=True, exclude_none=True) for t in tools]

    async def call_tool(
        self, name: str, arguments: Mapping[str, Any], *, identity: Mapping[str, str]
    ) -> dict[str, Any]:
        import mcp.types as mt
        from fastmcp import Client

        transport = self._transport({**identity, **trace_headers()})
        request = mt.CallToolRequest(
            params=mt.CallToolRequestParams(name=name, arguments=dict(arguments))
        )
        try:
            async with Client(transport, mode="legacy") as client:
                result = await client.session.send_request(request, mt.CallToolResult)
        except Exception as exc:
            error = next((e for e in root_causes(exc) if isinstance(e, MCPError)), None)
            if error is not None:
                raise UpstreamError(
                    error.error.code, error.error.message, error.error.data
                ) from exc
            raise _unavailable(exc) from exc
        out = result.model_dump(by_alias=True, exclude_none=True)
        out.pop("_meta", None)
        out.pop("resultType", None)
        return out


class _Shared(httpx2.AsyncBaseTransport):
    def __init__(self, connections: httpx2.AsyncBaseTransport) -> None:
        self._connections = connections

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await self._connections.handle_async_request(request)


def _client_factory(connections: httpx2.AsyncBaseTransport) -> Any:
    def factory(**kwargs: Any) -> httpx2.AsyncClient:
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = httpx2.Timeout(
                MCP_DEFAULT_TIMEOUT, read=MCP_DEFAULT_SSE_READ_TIMEOUT
            )
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return httpx2.AsyncClient(**kwargs, transport=_Shared(connections))

    return factory


def _unavailable(exc: BaseException) -> UpstreamUnavailable:
    blocked = next((e for e in root_causes(exc) if isinstance(e, AddressError)), None)
    if blocked is not None:
        return as_upstream_error(blocked)
    return UpstreamUnavailable(describe_error(exc))


def _connections() -> httpx2.AsyncHTTPTransport:
    limits = httpx2.Limits(
        max_connections=1000, max_keepalive_connections=100, keepalive_expiry=KEEPALIVE_S
    )
    return httpx2.AsyncHTTPTransport(limits=limits, trust_env=False)


class McpProxy:
    def __init__(self, *, guard: AddressGuard) -> None:
        self._external = pin(_connections(), guard)
        self._platform = _connections()

    async def aclose(self) -> None:
        await self._external.aclose()
        await self._platform.aclose()

    def _upstream(self, spec: UpstreamSpec, auth: UpstreamAuth) -> McpUpstream:
        return McpUpstream(
            spec.connection["url"],
            transport=spec.connection["transport"],
            headers=auth.headers,
            connections=self._platform if spec.platform else self._external,
        )

    async def discover(
        self, spec: UpstreamSpec, auth: UpstreamAuth, *, timeout_s: float
    ) -> Discovered:
        try:
            raw = await self._upstream(spec, auth).list_tools(timeout_s=timeout_s)
        except UpstreamUnavailable as exc:
            raise DiscoveryFailed(t("upstream.mcpUnreachable", exc=exc)) from exc
        return Discovered("mcp", tools=raw)

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        auth: UpstreamAuth,
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        return await self._upstream(spec, auth).call_tool(
            binding.name, arguments, identity=identity
        )
