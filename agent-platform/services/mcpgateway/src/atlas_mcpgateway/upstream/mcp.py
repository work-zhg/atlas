from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx2
from atlas_netguard import AddressError, AddressGuard, pin
from mcp.shared._httpx_utils import MCP_DEFAULT_SSE_READ_TIMEOUT, MCP_DEFAULT_TIMEOUT
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED

from ..i18n import t
from . import (
    AuthHint,
    ConnectProblem,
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
_MCP_CONTENT = ("application/json", "text/event-stream")
_PARSE_ERROR = -32700
_NEVER_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)


@dataclass
class _Answer:
    status: int = 0
    content_type: str = ""
    challenge: str | None = None

    def hear(self, response: httpx2.Response) -> None:
        self.status = response.status_code
        self.content_type = response.headers.get("content-type", "").partition(";")[0].lower()
        self.challenge = response.headers.get("www-authenticate")

    def speaks_mcp(self, error: MCPError | None) -> bool:
        parsed = error is not None and error.error.code != _PARSE_ERROR
        return parsed and self.status < 300 and self.content_type in _MCP_CONTENT

    def broke_off(self, error: MCPError) -> bool:
        return error.error.code == CONNECTION_CLOSED and self.content_type == "text/event-stream"

    def turned_away(self) -> bool:
        return 400 <= self.status < 500


class McpUpstream:
    def __init__(
        self,
        url: str,
        *,
        transport: str,
        headers: Mapping[str, str],
        connections: httpx2.AsyncBaseTransport,
        with_credential: bool = False,
    ) -> None:
        self.url = url
        self.transport = transport
        self.headers = dict(headers)
        self.connections = connections
        self.with_credential = with_credential
        self._answer = _Answer()

    def _transport(self, extra: Mapping[str, str] | None = None) -> Any:
        from fastmcp.client.transports import SSETransport, StreamableHttpTransport

        headers = {**self.headers, **(extra or {})}
        self._answer = _Answer()
        first = "GET" if self.transport == "sse" else "POST"
        factory = _client_factory(_Shared(self.connections, self._answer, method=first))
        if self.transport == "sse":
            return SSETransport(self.url, headers=headers, httpx_client_factory=factory)
        return StreamableHttpTransport(self.url, headers=headers, httpx_client_factory=factory)

    async def discover(self, *, timeout_s: float) -> Discovered:
        from fastmcp import Client

        try:
            async with asyncio.timeout(timeout_s):
                async with Client(self._transport(), mode="legacy") as client:
                    about = client.initialize_result
                    tools = await client.list_tools(max_pages=100)
        except TimeoutError as exc:
            raise UpstreamUnavailable(t("upstream.noAnswer", count=round(timeout_s))) from exc
        except Exception as exc:
            raise self._unavailable(exc) from exc
        who = about.server_info if about is not None else None
        return Discovered(
            "mcp",
            tools=[t.model_dump(by_alias=True, exclude_none=True) for t in tools],
            title=(who.title or who.name) if who is not None else "",
            about=(about.instructions or "") if about is not None else "",
        )

    async def call_tool(
        self, name: str, arguments: Mapping[str, Any], *, identity: Mapping[str, str]
    ) -> dict[str, Any]:
        import mcp.types as mt
        from fastmcp import Client

        transport = self._transport({**identity, **trace_headers()})
        request = mt.CallToolRequest(
            params=mt.CallToolRequestParams(name=name, arguments=dict(arguments))
        )
        sending = False
        try:
            async with Client(transport, mode="legacy") as client:
                sending = True
                result = await client.session.send_request(request, mt.CallToolResult)
        except Exception as exc:
            error = _mcp_error(exc)
            dropped = error is not None and self._answer.broke_off(error)
            if error is not None and not dropped and self._answer.speaks_mcp(error):
                raise UpstreamError(
                    error.error.code, error.error.message, error.error.data
                ) from exc
            failure = self._unavailable(exc)
            failure.sent = sending and not self._answer.turned_away() and not _never_sent(exc)
            if self._answer.status == 403:
                failure.problem = ConnectProblem.SERVICE_ERROR
            raise failure from exc
        out = result.model_dump(by_alias=True, exclude_none=True)
        out.pop("_meta", None)
        out.pop("resultType", None)
        return out

    def _unavailable(self, exc: BaseException) -> UpstreamUnavailable:
        blocked = next((e for e in root_causes(exc) if isinstance(e, AddressError)), None)
        if blocked is not None:
            return as_upstream_error(blocked)
        answer = self._answer
        if answer.status in (401, 403):
            return UpstreamUnavailable(
                t("upstream.refused", status=answer.status),
                ConnectProblem.refused(with_credential=self.with_credential),
                AuthHint.of(answer.challenge),
            )
        if not answer.status or answer.status >= 500:
            return UpstreamUnavailable(describe_error(exc))
        if answer.speaks_mcp(_mcp_error(exc)):
            return UpstreamUnavailable(describe_error(exc), ConnectProblem.SERVICE_ERROR)
        return UpstreamUnavailable(describe_error(exc), ConnectProblem.NOT_MCP)


class _Shared(httpx2.AsyncBaseTransport):
    def __init__(
        self, connections: httpx2.AsyncBaseTransport, answer: _Answer, *, method: str
    ) -> None:
        self._connections, self._answer, self._method = connections, answer, method

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        response = await self._connections.handle_async_request(request)
        if request.method == self._method:
            self._answer.hear(response)
        return response


def _never_sent(exc: BaseException) -> bool:
    return any(isinstance(e, _NEVER_SENT) for e in root_causes(exc))


def _mcp_error(exc: BaseException) -> MCPError | None:
    return next((e for e in root_causes(exc) if isinstance(e, MCPError)), None)


def _client_factory(shared: _Shared) -> Any:
    def factory(**kwargs: Any) -> httpx2.AsyncClient:
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = httpx2.Timeout(
                MCP_DEFAULT_TIMEOUT, read=MCP_DEFAULT_SSE_READ_TIMEOUT
            )
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return httpx2.AsyncClient(**kwargs, transport=shared)

    return factory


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
            with_credential=spec.credential.given,
        )

    async def discover(
        self, spec: UpstreamSpec, auth: UpstreamAuth, *, timeout_s: float
    ) -> Discovered:
        try:
            return await self._upstream(spec, auth).discover(timeout_s=timeout_s)
        except UpstreamUnavailable as exc:
            raise DiscoveryFailed.of(exc, t("upstream.mcpUnreachable", exc=exc)) from exc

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
